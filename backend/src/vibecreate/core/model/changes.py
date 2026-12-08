"""Change sets: the only way project state changes.

:func:`apply_change_set` is a pure function from (version, change set) to either a new
version or the findings that prevent it. :func:`describe` renders a change set as a
plain-text diff for review.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from vibecreate.core.model.edges import Edge
from vibecreate.core.model.ids import require_prefix
from vibecreate.core.model.nodes import Component, Node, Process, Source
from vibecreate.core.model.project import ProjectVersion, validate
from vibecreate.core.packs.registry import PackRegistry
from vibecreate.core.validation.findings import Finding, error, has_errors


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


class RemoveEdge(BaseModel):
    """Remove an existing edge."""

    model_config = ConfigDict(frozen=True)

    op: Literal["remove_edge"] = "remove_edge"
    edge_id: str
    reason: str


Operation = Annotated[
    AddNode | UpdateNode | RemoveNode | AddEdge | RemoveEdge, Field(discriminator="op")
]


class ChangeSet(BaseModel):
    """An ordered list of operations with an author and a summary."""

    model_config = ConfigDict(frozen=True)

    id: str
    author: Source
    summary: str
    operations: list[Operation]

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        return require_prefix(value, "change_set")


class ApplyResult(BaseModel):
    """The outcome of applying a change set.

    On success ``version`` is the new version and ``findings`` holds any warnings. On
    failure ``version`` is None and ``findings`` holds at least one error.
    """

    model_config = ConfigDict(frozen=True)

    version: ProjectVersion | None
    findings: list[Finding]

    @property
    def ok(self) -> bool:
        """True if the change set was applied."""
        return self.version is not None


def apply_change_set(
    version: ProjectVersion, change_set: ChangeSet, registry: PackRegistry
) -> ApplyResult:
    """Apply ``change_set`` to ``version`` and validate the result.

    Operations are applied in order. The resulting version (``version.version + 1``) is
    validated in full with :func:`~vibecreate.core.model.project.validate`; any error
    rejects the whole change set. The input version is never modified.
    """
    nodes: dict[str, Node] = {n.id: n for n in version.nodes}
    edges: dict[str, Edge] = {e.id: e for e in version.edges}
    removed: list[str] = []
    findings: list[Finding] = []

    for index, op in enumerate(change_set.operations, start=1):
        where = f"operation {index} ({op.op})"
        if isinstance(op, AddNode):
            if op.node.id in nodes or op.node.id in edges:
                findings.append(error("change.id_exists", f"{where}: {op.node.id} exists"))
            else:
                nodes[op.node.id] = op.node
        elif isinstance(op, UpdateNode):
            old = nodes.get(op.node.id)
            if old is None:
                findings.append(error("change.node_missing", f"{where}: no node {op.node.id}"))
            elif old.type != op.node.type:
                findings.append(
                    error(
                        "change.type_changed",
                        f"{where}: {op.node.id} is a {old.type}, not a {op.node.type}",
                        op.node.id,
                    )
                )
            else:
                nodes[op.node.id] = op.node
        elif isinstance(op, RemoveNode):
            if nodes.pop(op.node_id, None) is None:
                findings.append(error("change.node_missing", f"{where}: no node {op.node_id}"))
            else:
                removed.append(op.node_id)
        elif isinstance(op, AddEdge):
            if op.edge.id in edges or op.edge.id in nodes:
                findings.append(error("change.id_exists", f"{where}: {op.edge.id} exists"))
            else:
                edges[op.edge.id] = op.edge
        elif edges.pop(op.edge_id, None) is None:
            findings.append(error("change.edge_missing", f"{where}: no edge {op.edge_id}"))

    if findings:
        return ApplyResult(version=None, findings=findings)

    candidate = ProjectVersion(
        project_id=version.project_id,
        version=version.version + 1,
        nodes=list(nodes.values()),
        edges=list(edges.values()),
        parent_version=version.version,
        change_set_id=change_set.id,
    )
    findings = _check_removals(version, candidate, removed) + validate(candidate, registry)
    if has_errors(findings):
        return ApplyResult(version=None, findings=findings)
    return ApplyResult(version=candidate, findings=findings)


def _check_removals(
    before: ProjectVersion, after: ProjectVersion, removed: list[str]
) -> list[Finding]:
    """Report removed nodes that are still linked by edges or connections."""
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
            if connected:
                findings.append(
                    error(
                        "change.remove_connected_node",
                        f"cannot remove {node_id}: its ports are still used by "
                        f"connection(s) {connected}",
                        node_id,
                        *connected,
                    )
                )
    return findings


def describe(change_set: ChangeSet, before: ProjectVersion) -> str:
    """Return a plain-text diff of ``change_set`` against ``before``, one line per operation.

    ``+`` adds, ``~`` updates and ``-`` removes; each line ends with the operation's reason.
    Example: ``+ Component cmp_x "Name" (some_kind) -- reason``.
    """
    nodes: dict[str, Node] = before.nodes_by_id()
    edges: dict[str, Edge] = {e.id: e for e in before.edges}
    lines: list[str] = []
    for op in change_set.operations:
        if isinstance(op, AddNode):
            line = f"+ {_node_label(op.node)}"
            nodes[op.node.id] = op.node
        elif isinstance(op, UpdateNode):
            old = nodes.get(op.node.id)
            changed = _changed_fields(old, op.node) if old is not None else ["(new)"]
            line = f"~ {_node_label(op.node)}: {', '.join(changed) or 'no changes'}"
            nodes[op.node.id] = op.node
        elif isinstance(op, RemoveNode):
            gone = nodes.get(op.node_id)
            line = f"- {_node_label(gone) if gone else op.node_id + ' (not found)'}"
        elif isinstance(op, AddEdge):
            line = f"+ {_edge_label(op.edge, nodes)}"
            edges[op.edge.id] = op.edge
        else:
            old_edge = edges.get(op.edge_id)
            line = f"- {_edge_label(old_edge, nodes) if old_edge else op.edge_id + ' (not found)'}"
        lines.append(f"{line} -- {op.reason}")
    return "\n".join(lines)


def _node_label(node: Node) -> str:
    label = f'{node.type.capitalize()} {node.id} "{node.name}"'
    if isinstance(node, Component | Process):
        label += f" ({node.kind})"
    return label


def _short(node_id: str, nodes: dict[str, Node]) -> str:
    node = nodes.get(node_id)
    return f'{node_id} "{node.name}"' if node else node_id


def _edge_label(edge: Edge, nodes: dict[str, Node]) -> str:
    return (
        f"Edge {edge.id}: {_short(edge.source, nodes)} --{edge.type}--> "
        f"{_short(edge.target, nodes)}"
    )


def _changed_fields(old: Node, new: Node) -> list[str]:
    old_fields, new_fields = dict(old), dict(new)
    return [name for name in new_fields if old_fields.get(name) != new_fields[name]]
