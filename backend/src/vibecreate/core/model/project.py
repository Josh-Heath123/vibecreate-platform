"""Project versions (immutable snapshots of the graph) and whole-version validation."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping

from pydantic import BaseModel, ConfigDict, Field

from vibecreate.core.model.edges import EDGE_RULES, Edge
from vibecreate.core.model.nodes import Component, Connection, Node, Parameter, Port, Process
from vibecreate.core.model.units import Quantity, check_dimension
from vibecreate.core.packs.registry import PackRegistry, PropertySpec
from vibecreate.core.validation.findings import Finding, error, has_errors, warning


class ProjectVersion(BaseModel):
    """One immutable version of a project's graph.

    Version 0 is the empty project. Each applied change set produces the next version,
    recording the version it was made from and the change set's ID.
    """

    model_config = ConfigDict(frozen=True)

    project_id: str
    version: int = Field(default=0, ge=0)
    nodes: list[Node] = []
    edges: list[Edge] = []
    parent_version: int | None = None
    change_set_id: str | None = None

    def node(self, node_id: str) -> Node | None:
        """Return the node with ``node_id``, or None."""
        return next((n for n in self.nodes if n.id == node_id), None)

    def nodes_by_id(self) -> dict[str, Node]:
        """Return all nodes keyed by ID (the last one wins if IDs are duplicated)."""
        return {n.id: n for n in self.nodes}

    def components(self) -> Iterator[Component]:
        """Iterate over the component nodes."""
        return (n for n in self.nodes if isinstance(n, Component))

    def connections(self) -> Iterator[Connection]:
        """Iterate over the connection nodes."""
        return (n for n in self.nodes if isinstance(n, Connection))

    def port_owners(self) -> dict[str, Component]:
        """Return the component that owns each port, keyed by port ID."""
        return {p.id: c for c in self.components() for p in c.ports}


def empty_version(project_id: str) -> ProjectVersion:
    """Return version 0 of a project: no nodes and no edges."""
    return ProjectVersion(project_id=project_id)


def validate(version: ProjectVersion, registry: PackRegistry) -> list[Finding]:
    """Check a version for structural consistency and against the pack registry.

    Checks: no duplicate IDs (nodes, edges and ports share one ID space); every edge
    references existing nodes and is allowed between their types; every connection
    references existing ports; component kinds, process kinds and port types are
    registered and their parameters/properties match the registered specs; connected ports
    share a domain; and every registered port compatibility rule passes. Compatibility
    rules only see ports that passed their own checks, so a rule may rely on the port
    type's registered spec (for example, that a property has the right dimension).
    """
    findings: list[Finding] = []
    findings += _check_duplicate_ids(version)
    nodes = version.nodes_by_id()
    findings += _check_edges(version.edges, nodes)
    invalid_ports: set[str] = set()
    for node in version.nodes:
        if isinstance(node, Component):
            findings += _check_component(node, registry, invalid_ports)
        elif isinstance(node, Process) and not registry.has_process_kind(node.kind):
            findings.append(
                error(
                    "process.unregistered_kind",
                    f"process kind {node.kind!r} is not registered",
                    node.id,
                )
            )
    findings += _check_connections(version, registry, invalid_ports)
    return findings


def _check_duplicate_ids(version: ProjectVersion) -> list[Finding]:
    ids = [n.id for n in version.nodes] + [e.id for e in version.edges]
    ids += [p.id for c in version.components() for p in c.ports]
    return [
        error("id.duplicate", f"ID {id_!r} is used {count} times", id_)
        for id_, count in Counter(ids).items()
        if count > 1
    ]


def _check_edges(edges: Iterable[Edge], nodes: Mapping[str, Node]) -> list[Finding]:
    findings: list[Finding] = []
    for edge in edges:
        missing = [end for end in (edge.source, edge.target) if end not in nodes]
        if missing:
            findings.append(
                error(
                    "edge.dangling",
                    f"edge {edge.id} ({edge.type}) references missing node(s) {missing}",
                    edge.id,
                    *missing,
                )
            )
            continue
        if edge.source == edge.target:
            findings.append(
                error("edge.self_loop", f"edge {edge.id} links {edge.source} to itself", edge.id)
            )
            continue
        source_type, target_type = nodes[edge.source].type, nodes[edge.target].type
        if not EDGE_RULES[edge.type].allows(source_type, target_type):
            findings.append(
                error(
                    "edge.type_not_allowed",
                    f"a {source_type} may not have a {edge.type!r} edge to a {target_type}",
                    edge.id,
                    edge.source,
                    edge.target,
                )
            )
    return findings


def _check_component(
    component: Component, registry: PackRegistry, invalid_ports: set[str]
) -> list[Finding]:
    """Check a component and its ports; add the IDs of ports with errors to ``invalid_ports``."""
    findings: list[Finding] = []
    spec = registry.component_kind(component.kind)
    if spec is None:
        findings.append(
            error(
                "component.unregistered_kind",
                f"component kind {component.kind!r} is not registered",
                component.id,
            )
        )
    else:
        findings += _check_values(
            component.parameters, spec.parameters, "component", f"{component.id}", component.id
        )
    for port in component.ports:
        port_findings = _check_port(port, component, registry)
        if has_errors(port_findings):
            invalid_ports.add(port.id)
        findings += port_findings
    return findings


def _check_port(port: Port, owner: Component, registry: PackRegistry) -> list[Finding]:
    spec = registry.port_type(port.port_type)
    where = f"port {port.id} of {owner.id}"
    if spec is None:
        return [
            error(
                "port.unregistered_type",
                f"{where}: port type {port.port_type!r} is not registered",
                owner.id,
            )
        ]
    findings: list[Finding] = []
    if port.domain != spec.domain:
        findings.append(
            error(
                "port.domain_mismatch",
                f"{where}: domain {port.domain!r} but port type {port.port_type!r} "
                f"is {spec.domain!r}",
                owner.id,
            )
        )
    findings += _check_values(port.properties, spec.properties, "port", where, owner.id)
    return findings


def _check_values(
    values: Mapping[str, Parameter],
    specs: Mapping[str, PropertySpec],
    prefix: str,
    where: str,
    node_id: str,
) -> list[Finding]:
    """Check parameters or port properties against registered specs."""
    findings: list[Finding] = []
    for name, spec in specs.items():
        if name not in values:
            if spec.required:
                findings.append(
                    error(f"{prefix}.missing_value", f"{where}: {name!r} is required", node_id)
                )
            continue
        value = values[name].value
        if not _has_kind(value, spec):
            findings.append(
                error(
                    f"{prefix}.value_type",
                    f"{where}: {name!r} must be a {spec.kind}, got {value!r}",
                    node_id,
                )
            )
        elif (
            isinstance(value, Quantity)
            and spec.dimension is not None
            and not check_dimension(value, spec.dimension)
        ):
            findings.append(
                error(
                    f"{prefix}.value_dimension",
                    f"{where}: {name!r} must be a {spec.dimension}, got {value}",
                    node_id,
                )
            )
    for name in values.keys() - specs.keys():
        findings.append(
            warning(f"{prefix}.unknown_value", f"{where}: {name!r} is not in the spec", node_id)
        )
    return findings


def _has_kind(value: object, spec: PropertySpec) -> bool:
    if spec.kind == "quantity":
        return isinstance(value, Quantity)
    if spec.kind == "boolean":
        return isinstance(value, bool)
    if spec.kind == "number":
        return isinstance(value, int | float) and not isinstance(value, bool)
    return isinstance(value, str)


def _check_connections(
    version: ProjectVersion, registry: PackRegistry, invalid_ports: set[str]
) -> list[Finding]:
    findings: list[Finding] = []
    owners = version.port_owners()
    for connection in version.connections():
        missing = [p for p in (connection.port_a, connection.port_b) if p not in owners]
        if missing:
            findings.append(
                error(
                    "connection.unknown_port",
                    f"connection {connection.id} references missing port(s) {missing}",
                    connection.id,
                )
            )
            continue
        if connection.port_a == connection.port_b:
            findings.append(
                error(
                    "connection.self_loop",
                    f"connection {connection.id} connects a port to itself",
                    connection.id,
                )
            )
            continue
        owner_a, owner_b = owners[connection.port_a], owners[connection.port_b]
        port_a, port_b = owner_a.port(connection.port_a), owner_b.port(connection.port_b)
        assert port_a is not None and port_b is not None  # owners maps each port to its owner
        ids = (connection.id, owner_a.id, owner_b.id)
        if port_a.domain != port_b.domain:
            findings.append(
                error(
                    "connection.domain_mismatch",
                    f"connection {connection.id} links a {port_a.domain} port to a "
                    f"{port_b.domain} port",
                    *ids,
                )
            )
            continue
        if not {port_a.id, port_b.id} & invalid_ports:
            for rule in registry.compatibility_rules:
                findings += [_with_ids(f, ids) for f in rule(port_a, port_b)]
    return findings


def _with_ids(finding: Finding, ids: Iterable[str]) -> Finding:
    """Add the connection and component IDs to a finding returned by a pack rule."""
    extra = [i for i in ids if i not in finding.node_ids]
    return finding.model_copy(update={"node_ids": [*extra, *finding.node_ids]})
