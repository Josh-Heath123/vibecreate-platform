"""Change sets: the only way project state changes.

:func:`parse_change_set` turns raw input into a change set or ``schema.invalid`` findings.
:func:`apply_change_set` is a pure function from (version, change set) to either a new
version or the findings that prevent it. :func:`diff` compares two versions value by
value; :func:`describe` renders a change set as plain text for review.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from vibecreate.core.model.edges import Edge
from vibecreate.core.model.ids import require_prefix
from vibecreate.core.model.nodes import Component, Net, NetMember, Node, Port, Process, Source
from vibecreate.core.model.project import ProjectVersion, validate
from vibecreate.core.packs.registry import PackRegistry
from vibecreate.core.validation.findings import Finding, error, info


class AddNode(BaseModel):
    """Add a node whose ID is not yet in the version."""

    model_config = ConfigDict(frozen=True)

    op: Literal["add_node"] = "add_node"
    node: Node
    reason: str


class UpdateNode(BaseModel):
    """Replace an existing node (same ID, same type) with ``node`` in full."""

    model_config = ConfigDict(frozen=True)

    op: Literal["update_node"] = "update_node"
    node: Node
    reason: str


class RemoveNode(BaseModel):
    """Remove a node. Its edges and connections must be removed by the same change set."""

    model_config = ConfigDict(frozen=True)

    op: Literal["remove_node"] = "remove_node"
    node_id: str
    reason: str


class AddEdge(BaseModel):
    """Add an edge whose ID is not yet in the version."""

    model_config = ConfigDict(frozen=True)

    op: Literal["add_edge"] = "add_edge"
    edge: Edge
    reason: str


class UpdateEdge(BaseModel):
    """Replace the non-identity fields of an existing edge, found by its ID.

    ``edge`` must have the same ``type``, ``source`` and ``target`` as the edge it
    replaces (changing those is a remove and an add); today the only other field is
    ``input_version``. An update equal to the current edge is a ``change.noop``.
    """

    model_config = ConfigDict(frozen=True)

    op: Literal["update_edge"] = "update_edge"
    edge: Edge
    reason: str


class RemoveEdge(BaseModel):
    """Remove an existing edge."""

    model_config = ConfigDict(frozen=True)

    op: Literal["remove_edge"] = "remove_edge"
    edge_id: str
    reason: str


Operation = Annotated[
    AddNode | UpdateNode | RemoveNode | AddEdge | UpdateEdge | RemoveEdge,
    Field(discriminator="op"),
]


class ChangeSet(BaseModel):
    """An ordered list of operations with an author and a summary."""

    model_config = ConfigDict(frozen=True)

    id: str
    author: Source
    summary: str
    operations: tuple[Operation, ...]

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        return require_prefix(value, "change_set")


class ApplyResult(BaseModel):
    """The outcome of applying a change set.

    ``findings`` are all findings on the resulting version (on the rejected candidate if
    the change set was rejected), after a ``change.noop`` info finding for each update
    that changed nothing. If every operation was such a no-op, no new version is created
    and ``version`` is the input version itself. ``new_errors`` are the errors that were not already
    present on the previous version, by identity ``(code, node_ids, port_ids)``; any new
    error rejects the change set, and then ``version`` is None. ``pre_existing_errors``
    were already present and do not block.
    """

    model_config = ConfigDict(frozen=True)

    version: ProjectVersion | None
    findings: tuple[Finding, ...]
    new_errors: tuple[Finding, ...] = ()
    pre_existing_errors: tuple[Finding, ...] = ()

    @property
    def ok(self) -> bool:
        """True if the change set was applied."""
        return self.version is not None


def parse_change_set(data: object) -> ChangeSet | list[Finding]:
    """Turn raw input (a dict, or JSON text or bytes) into a change set.

    Never raises for bad input: every schema error becomes a ``schema.invalid`` finding
    whose message starts with the location of the error.
    """
    try:
        if isinstance(data, str | bytes | bytearray):
            return ChangeSet.model_validate_json(data)
        return ChangeSet.model_validate(data)
    except ValidationError as exc:
        return [
            error(
                "schema.invalid",
                f"{'.'.join(str(part) for part in e['loc']) or '(root)'}: {e['msg']}",
            )
            for e in exc.errors()
        ]


def apply_change_set(
    version: ProjectVersion, change_set: ChangeSet, registry: PackRegistry
) -> ApplyResult:
    """Apply ``change_set`` to ``version`` and validate the result.

    Operations are applied in order, and ``created_in``/``updated_in`` are stamped (AddNode:
    both are the new version; UpdateNode: ``created_in`` is kept from the old node). An
    UpdateNode equal to the current node (ignoring the stamps), or an UpdateEdge equal to
    the current edge, is skipped with a ``change.noop`` info finding, so it marks nothing
    stale; if every operation is a no-op, the input version is returned unchanged. An
    UpdateEdge that changes an edge's type, source or target fails with
    ``change.edge_identity_changed``. The
    resulting version (``version.version + 1``) is validated in full and compared with the
    findings of ``version``: the change set is rejected only if it adds an error that was
    not already present. A failing operation (for example adding an existing ID) always
    rejects. The input version is never modified.
    """
    number = version.version + 1
    nodes: dict[str, Node] = {n.id: n for n in version.nodes}
    edges: dict[str, Edge] = {e.id: e for e in version.edges}
    removed: list[str] = []
    failures: list[Finding] = []
    noops: list[Finding] = []

    for index, op in enumerate(change_set.operations, start=1):
        where = f"operation {index} ({op.op})"
        if isinstance(op, AddNode):
            if op.node.id in nodes or op.node.id in edges:
                failures.append(error("change.id_exists", f"{where}: {op.node.id} exists"))
            else:
                nodes[op.node.id] = _stamped(op.node, number, number)
        elif isinstance(op, UpdateNode):
            old = nodes.get(op.node.id)
            if old is None:
                failures.append(error("change.node_missing", f"{where}: no node {op.node.id}"))
            elif old.type != op.node.type:
                failures.append(
                    error(
                        "change.type_changed",
                        f"{where}: {op.node.id} is a {old.type}, not a {op.node.type}",
                        op.node.id,
                    )
                )
            elif _stamped(op.node, old.created_in, old.updated_in) == old:
                noops.append(info("change.noop", f"{where}: {op.node.id} is unchanged", op.node.id))
            else:
                nodes[op.node.id] = _stamped(op.node, old.created_in, number)
        elif isinstance(op, RemoveNode):
            if nodes.pop(op.node_id, None) is None:
                failures.append(error("change.node_missing", f"{where}: no node {op.node_id}"))
            else:
                removed.append(op.node_id)
        elif isinstance(op, AddEdge):
            if op.edge.id in edges or op.edge.id in nodes:
                failures.append(error("change.id_exists", f"{where}: {op.edge.id} exists"))
            else:
                edges[op.edge.id] = op.edge
        elif isinstance(op, UpdateEdge):
            old_edge = edges.get(op.edge.id)
            if old_edge is None:
                failures.append(error("change.edge_missing", f"{where}: no edge {op.edge.id}"))
            elif _edge_identity(old_edge) != _edge_identity(op.edge):
                failures.append(
                    error(
                        "change.edge_identity_changed",
                        f"{where}: {op.edge.id} is {_identity_text(old_edge)}; its type, "
                        "source and target cannot change (remove it and add a new edge)",
                        op.edge.id,
                    )
                )
            elif old_edge == op.edge:
                noops.append(info("change.noop", f"{where}: {op.edge.id} is unchanged", op.edge.id))
            else:
                edges[op.edge.id] = op.edge
        elif edges.pop(op.edge_id, None) is None:
            failures.append(error("change.edge_missing", f"{where}: no edge {op.edge_id}"))

    if failures:
        return ApplyResult(version=None, findings=(*noops, *failures), new_errors=tuple(failures))
    if change_set.operations and len(noops) == len(change_set.operations):
        current = validate(version, registry)
        return ApplyResult(
            version=version,
            findings=(*noops, *current),
            pre_existing_errors=tuple(f for f in current if f.severity == "error"),
        )

    candidate = ProjectVersion(
        project_id=version.project_id,
        version=number,
        nodes=tuple(nodes.values()),
        edges=tuple(edges.values()),
        parent_version=version.version,
        change_set_id=change_set.id,
    )
    findings = noops + _check_removals(version, candidate, removed) + validate(candidate, registry)
    previous = {f.key for f in validate(version, registry) if f.severity == "error"}
    errors = [f for f in findings if f.severity == "error"]
    new_errors = tuple(f for f in errors if f.key not in previous)
    return ApplyResult(
        version=None if new_errors else candidate,
        findings=tuple(findings),
        new_errors=new_errors,
        pre_existing_errors=tuple(f for f in errors if f.key in previous),
    )


def _edge_identity(edge: Edge) -> tuple[str, str, str]:
    return (edge.type, edge.source, edge.target)


def _identity_text(edge: Edge) -> str:
    return f"{edge.source} -{edge.type}-> {edge.target}"


def _stamped(node: Node, created_in: int, updated_in: int) -> Node:
    return node.model_copy(update={"created_in": created_in, "updated_in": updated_in})


def _check_removals(
    before: ProjectVersion, after: ProjectVersion, removed: list[str]
) -> list[Finding]:
    """Report removed nodes that are still linked by edges, connections or nets."""
    findings: list[Finding] = []
    old_nodes = before.nodes_by_id()
    for node_id in removed:
        linked = [e.id for e in after.edges if node_id in (e.source, e.target)]
        if linked:
            findings.append(
                error(
                    "change.remove_linked_node",
                    f"cannot remove {node_id}: still linked by edge(s) {linked}",
                    node_id,
                    *linked,
                )
            )
        old = old_nodes[node_id]
        if isinstance(old, Component):
            ports = {p.id for p in old.ports}
            connected = [c.id for c in after.connections() if {c.port_a, c.port_b} & ports]
            connected += [n.id for n in after.nets() if set(n.port_ids) & ports]
            if connected:
                findings.append(
                    error(
                        "change.remove_connected_node",
                        f"cannot remove {node_id}: its ports are still used by "
                        f"connection(s) or net(s) {connected}",
                        node_id,
                        *connected,
                    )
                )
    return findings


# --- Structured diff -------------------------------------------------------------------

_UNDIFFED_FIELDS = frozenset(
    {"id", "type", "created_in", "updated_in", "parameters", "ports", "members"}
)
"""Node fields diffed specially (parameters, ports, net members) or not at all."""


class ValueChange(BaseModel):
    """One value that differs. ``before`` or ``after`` is None when the value is absent.

    ``path`` locates the value in its node or edge: ``("name",)`` for a field,
    ``("parameters", "<name>")``, ``("ports", "<port id>")`` for an added or removed
    port, ``("ports", "<port id>", "<field>")`` and
    ``("ports", "<port id>", "properties", "<name>")``; for a net,
    ``("members", "<port id>")`` for an added or removed member,
    ``("members", "<port id>", "role")`` for a changed role and ``("members",)`` when only
    the order of the members changed.
    """

    model_config = ConfigDict(frozen=True)

    path: tuple[str, ...]
    before: Any = None
    after: Any = None

    def label(self) -> str:
        """The path as text: ``prt_x.size`` for a port property, otherwise dotted."""
        if self.path[0] == "ports":
            return ".".join(p for p in self.path[1:] if p != "properties")
        if self.path[0] == "members" and len(self.path) > 1:
            return f"members[{self.path[1]}]" + "".join(f".{p}" for p in self.path[2:])
        return ".".join(self.path)


class NodeDiff(BaseModel):
    """The value changes of one node present in both versions."""

    model_config = ConfigDict(frozen=True)

    node_id: str
    changes: tuple[ValueChange, ...]


class EdgeDiff(BaseModel):
    """The value changes of one edge present in both versions."""

    model_config = ConfigDict(frozen=True)

    edge_id: str
    changes: tuple[ValueChange, ...]


class VersionDiff(BaseModel):
    """What differs between two versions. ``created_in``/``updated_in`` are ignored."""

    model_config = ConfigDict(frozen=True)

    added_nodes: tuple[str, ...] = ()
    removed_nodes: tuple[str, ...] = ()
    changed_nodes: tuple[NodeDiff, ...] = ()
    added_edges: tuple[str, ...] = ()
    removed_edges: tuple[str, ...] = ()
    changed_edges: tuple[EdgeDiff, ...] = ()

    @property
    def is_empty(self) -> bool:
        """True if the versions do not differ."""
        return not any(
            (
                self.added_nodes,
                self.removed_nodes,
                self.changed_nodes,
                self.added_edges,
                self.removed_edges,
                self.changed_edges,
            )
        )


def diff(before: ProjectVersion, after: ProjectVersion) -> VersionDiff:
    """Return the structured difference from ``before`` to ``after``."""
    old_nodes, new_nodes = before.nodes_by_id(), after.nodes_by_id()
    old_edges = {e.id: e for e in before.edges}
    new_edges = {e.id: e for e in after.edges}
    changed_nodes = [
        NodeDiff(node_id=node_id, changes=changes)
        for node_id, node in new_nodes.items()
        if node_id in old_nodes and (changes := node_changes(old_nodes[node_id], node))
    ]
    changed_edges = [
        EdgeDiff(edge_id=edge_id, changes=tuple(edge_changes))
        for edge_id, edge in new_edges.items()
        if edge_id in old_edges
        and (edge_changes := _field_changes(old_edges[edge_id], edge, {"id"}))
    ]
    return VersionDiff(
        added_nodes=tuple(i for i in new_nodes if i not in old_nodes),
        removed_nodes=tuple(i for i in old_nodes if i not in new_nodes),
        changed_nodes=tuple(changed_nodes),
        added_edges=tuple(i for i in new_edges if i not in old_edges),
        removed_edges=tuple(i for i in old_edges if i not in new_edges),
        changed_edges=tuple(changed_edges),
    )


def node_changes(old: Node, new: Node) -> tuple[ValueChange, ...]:
    """Return the value changes from ``old`` to ``new`` (the same node in two versions)."""
    changes = _field_changes(old, new, _UNDIFFED_FIELDS)
    changes += _mapping_changes(old.parameters, new.parameters, ("parameters",))
    old_ports = {p.id: p for p in old.ports} if isinstance(old, Component) else {}
    new_ports = {p.id: p for p in new.ports} if isinstance(new, Component) else {}
    for port_id in [*old_ports, *(p for p in new_ports if p not in old_ports)]:
        old_port, new_port = old_ports.get(port_id), new_ports.get(port_id)
        if old_port is None or new_port is None:
            changes.append(ValueChange(path=("ports", port_id), before=old_port, after=new_port))
            continue
        changes += _field_changes(old_port, new_port, {"id", "properties"}, ("ports", port_id))
        changes += _mapping_changes(
            old_port.properties, new_port.properties, ("ports", port_id, "properties")
        )
    if isinstance(old, Net) and isinstance(new, Net):
        changes += _member_changes(old.members, new.members)
    return tuple(changes)


def _member_changes(old: tuple[NetMember, ...], new: tuple[NetMember, ...]) -> list[ValueChange]:
    """Members added or removed and roles changed, by port ID; else a change of order."""
    if old == new:
        return []
    old_by_port = {m.port_id: m for m in old}
    new_by_port = {m.port_id: m for m in new}
    changes: list[ValueChange] = []
    for port_id in [*old_by_port, *(p for p in new_by_port if p not in old_by_port)]:
        before, after = old_by_port.get(port_id), new_by_port.get(port_id)
        if before is None or after is None:
            changes.append(ValueChange(path=("members", port_id), before=before, after=after))
        elif before.role != after.role:
            changes.append(
                ValueChange(path=("members", port_id, "role"), before=before.role, after=after.role)
            )
    return changes or [ValueChange(path=("members",), before=old, after=new)]


def _field_changes(
    old: BaseModel, new: BaseModel, skip: Iterable[str], prefix: tuple[str, ...] = ()
) -> list[ValueChange]:
    skipped = set(skip)
    return [
        ValueChange(path=(*prefix, name), before=getattr(old, name), after=getattr(new, name))
        for name in type(new).model_fields
        if name not in skipped and getattr(old, name, None) != getattr(new, name)
    ]


def _mapping_changes(
    old: Mapping[str, Any], new: Mapping[str, Any], prefix: tuple[str, ...]
) -> list[ValueChange]:
    """Compare two parameter mappings; report values (or whole parameters if only the
    ``derived``/``expression`` metadata differs)."""
    changes: list[ValueChange] = []
    for name in [*old, *(n for n in new if n not in old)]:
        before, after = old.get(name), new.get(name)
        if before == after:
            continue
        before_value = before.value if before is not None else None
        after_value = after.value if after is not None else None
        if before is not None and after is not None and before_value == after_value:
            before_value, after_value = before, after
        changes.append(ValueChange(path=(*prefix, name), before=before_value, after=after_value))
    return changes


# --- describe --------------------------------------------------------------------------


def describe(change_set: ChangeSet, before: ProjectVersion) -> str:
    """Return a plain-text diff of ``change_set`` against ``before``.

    One line per operation: ``+`` adds, ``~`` updates and ``-`` removes, ending with the
    operation's reason. An update is followed by one indented line per changed value,
    for example ``  ~ cmp_x.prt_x_1.size: M2.5 -> M3``, or for an edge
    ``  ~ art_x -generated_from-> cmp_x.input_version: 4 -> 7``.
    """
    nodes: dict[str, Node] = before.nodes_by_id()
    edges: dict[str, Edge] = {e.id: e for e in before.edges}
    lines: list[str] = []
    for op in change_set.operations:
        details: list[str] = []
        if isinstance(op, AddNode):
            line = f"+ {_node_label(op.node)}"
            nodes[op.node.id] = op.node
        elif isinstance(op, UpdateNode):
            old = nodes.get(op.node.id)
            line = f"~ {_node_label(op.node)}"
            if old is None:
                details = ["  (not found)"]
            else:
                details = [
                    f"  ~ {op.node.id}.{c.label()}: {_value(c.before)} -> {_value(c.after)}"
                    for c in node_changes(old, op.node)
                ] or ["  (no changes)"]
            nodes[op.node.id] = op.node
        elif isinstance(op, RemoveNode):
            gone = nodes.get(op.node_id)
            line = f"- {_node_label(gone) if gone else op.node_id + ' (not found)'}"
        elif isinstance(op, AddEdge):
            line = f"+ {_edge_label(op.edge, nodes)}"
            edges[op.edge.id] = op.edge
        elif isinstance(op, UpdateEdge):
            old_edge = edges.get(op.edge.id)
            line = f"~ {_edge_label(op.edge, nodes)}"
            if old_edge is None:
                details = ["  (not found)"]
            else:
                details = [
                    f"  ~ {_identity_text(old_edge)}.{c.label()}: "
                    f"{_value(c.before)} -> {_value(c.after)}"
                    for c in _field_changes(old_edge, op.edge, {"id"})
                ] or ["  (no changes)"]
            edges[op.edge.id] = op.edge
        else:
            old_edge = edges.get(op.edge_id)
            line = f"- {_edge_label(old_edge, nodes) if old_edge else op.edge_id + ' (not found)'}"
        lines.append(f"{line} -- {op.reason}")
        lines += details
    return "\n".join(lines)


def _value(value: object) -> str:
    if value is None:
        return "(none)"
    if isinstance(value, Port):
        return f"port {value.id} ({value.port_type})"
    if isinstance(value, NetMember):
        return value.port_id if value.role is None else f"{value.port_id} as {value.role}"
    if isinstance(value, tuple | frozenset):
        return "[" + ", ".join(_value(v) for v in value) + "]"
    return str(value)


def _node_label(node: Node) -> str:
    label = f'{node.type.capitalize()} {node.id} "{node.name}"'
    if isinstance(node, Component | Process):
        label += f" ({node.kind})"
    elif isinstance(node, Net):
        label += f" ({node.net_type})"
    return label


def _short(node_id: str, nodes: dict[str, Node]) -> str:
    node = nodes.get(node_id)
    return f'{node_id} "{node.name}"' if node else node_id


def _edge_label(edge: Edge, nodes: dict[str, Node]) -> str:
    label = (
        f"Edge {edge.id}: {_short(edge.source, nodes)} --{edge.type}--> "
        f"{_short(edge.target, nodes)}"
    )
    if edge.input_version is not None:
        label += f" (input version {edge.input_version})"
    return label
