"""Project versions (immutable snapshots of the graph) and whole-version validation."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping
from functools import partial
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from vibecreate.core.model.edges import EDGE_RULES, Edge, EdgeType
from vibecreate.core.model.frozen import FrozenDict
from vibecreate.core.model.nodes import (
    Component,
    Connection,
    Net,
    Node,
    Parameter,
    Port,
    Process,
    QuantityRange,
    RangeTarget,
    Requirement,
    ValueTarget,
)
from vibecreate.core.model.units import Quantity, check_dimension, same_dimension
from vibecreate.core.packs.registry import (
    ConnectionContext,
    NetContext,
    NetPort,
    NetTypeSpec,
    PackRegistry,
    PropertySpec,
    ValidatorContext,
)
from vibecreate.core.validation.findings import Finding, error, has_errors, info, warning


class ProjectVersion(BaseModel):
    """One immutable version of a project's graph.

    Version 0 is the empty project. Each applied change set produces the next version,
    recording the version it was made from and the change set's ID.
    """

    model_config = ConfigDict(frozen=True)

    project_id: str
    version: int = Field(default=0, ge=0)
    nodes: tuple[Node, ...] = ()
    edges: tuple[Edge, ...] = ()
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

    def nets(self) -> Iterator[Net]:
        """Iterate over the net nodes."""
        return (n for n in self.nodes if isinstance(n, Net))

    def port_owners(self) -> dict[str, Component]:
        """Return the component that owns each port, keyed by port ID."""
        return {p.id: c for c in self.components() for p in c.ports}

    def ports_by_id(self) -> dict[str, Port]:
        """Return every port, keyed by port ID."""
        return {p.id: p for c in self.components() for p in c.ports}


def linked(
    version: ProjectVersion,
    node_id: str,
    edge_type: EdgeType,
    direction: Literal["out", "in"] = "out",
) -> tuple[Node, ...]:
    """Return the nodes linked to ``node_id`` by edges of ``edge_type``, sorted by ID.

    ``direction="out"`` follows edges from ``node_id`` (``node_id --type--> result``),
    ``"in"`` edges to it (``result --type--> node_id``). Edges to missing nodes are
    skipped; a node linked by several such edges appears once.
    """
    nodes = version.nodes_by_id()
    ids = {
        (edge.target if direction == "out" else edge.source)
        for edge in version.edges
        if edge.type == edge_type
        and (edge.source if direction == "out" else edge.target) == node_id
    }
    return tuple(nodes[i] for i in sorted(ids) if i in nodes)


def empty_version(project_id: str) -> ProjectVersion:
    """Return version 0 of a project: no nodes and no edges."""
    return ProjectVersion(project_id=project_id)


def validate(version: ProjectVersion, registry: PackRegistry) -> list[Finding]:
    """Check a version for structural consistency and against the pack registry.

    In order: duplicate IDs (nodes, edges and ports share one ID space); edges (ends
    exist, allowed between their node types, ``input_version`` only and always on
    ``generated_from``); component and process kinds, port types and their
    parameters/properties against the registered specs; connections (ports exist,
    registered connection type, domains, ``max_connections``, then compatibility rules);
    nets (registered type, members exist and are allowed, a port in at most one net,
    member roles, then the net validator, which runs only if all of that passed);
    requirements; and finally model-level validators. A port on a coupled connection or
    net that lacks a coupled property gets a ``connection.coupled_property_missing``
    warning.

    Pack rules and validators only see ports that passed their own checks. A rule that
    raises becomes a ``pack.rule_failed`` error, unless the registry is strict.
    """
    findings: list[Finding] = []
    findings += _check_duplicate_ids(version)
    nodes = version.nodes_by_id()
    findings += _check_edges(version.edges, nodes)
    invalid_ports: set[str] = set()
    for node in version.nodes:
        if isinstance(node, Component):
            findings += _check_component(node, registry, invalid_ports)
        elif isinstance(node, Process):
            findings += _check_process(node, registry)
    findings += _check_ranges(version)
    findings += _check_connections(version, registry, invalid_ports)
    findings += _check_nets(version, registry, invalid_ports)
    for node in version.nodes:
        if isinstance(node, Requirement):
            findings += _check_requirement(node, nodes)
    context = ValidatorContext(
        port_types=registry.port_types(),
        port_owners=FrozenDict(version.port_owners()),
        invalid_ports=frozenset(invalid_ports),
    )
    for validator in registry.validators:
        findings += _run_pack_code(
            registry,
            validator.pack,
            validator.name,
            partial(validator.fn, version, context),
        )
    return findings


def _run_pack_code(
    registry: PackRegistry,
    pack: str,
    name: str,
    call: Callable[[], Iterable[Finding]],
    node_ids: Iterable[str] = (),
    port_ids: Iterable[str] = (),
) -> list[Finding]:
    """Run a pack rule or validator; turn an exception into ``pack.rule_failed``."""
    try:
        return list(call())
    except Exception as exc:
        if registry.strict:
            raise
        return [
            error(
                "pack.rule_failed",
                f"pack {pack!r} rule {name!r} raised {type(exc).__name__}: {exc}",
                *node_ids,
                port_ids=port_ids,
                rule=f"{pack}:{name}",
            )
        ]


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
        if edge.type == "generated_from" and edge.input_version is None:
            findings.append(
                error(
                    "edge.input_version_missing",
                    f"generated_from edge {edge.id} needs an input_version",
                    edge.id,
                )
            )
        elif edge.type != "generated_from" and edge.input_version is not None:
            findings.append(
                error(
                    "edge.input_version_not_allowed",
                    f"only generated_from edges carry an input_version, not {edge.type} "
                    f"edge {edge.id}",
                    edge.id,
                )
            )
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


def _check_ranges(version: ProjectVersion) -> list[Finding]:
    """Report every range-valued parameter or port property that is not a valid range."""
    findings: list[Finding] = []
    for node in version.nodes:
        values: list[tuple[Mapping[str, Parameter], str, tuple[str, ...]]]
        values = [(node.parameters, "", ())]
        if isinstance(node, Component):
            values += [(p.properties, f"{p.id}.", (p.id,)) for p in node.ports]
        for parameters, where, port_ids in values:
            for name, parameter in parameters.items():
                value = parameter.value
                problem = value.problem() if isinstance(value, QuantityRange) else None
                if problem is not None:
                    findings.append(
                        error(
                            "parameter.range_invalid",
                            f"{node.id}.{where}{name}: {problem}",
                            node.id,
                            port_ids=port_ids,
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
            component.parameters, spec.parameters, "component", component.id, component.id
        )
    for port in component.ports:
        port_findings = _check_port(port, component, registry)
        if has_errors(port_findings):
            invalid_ports.add(port.id)
        findings += port_findings
    return findings


def _check_process(process: Process, registry: PackRegistry) -> list[Finding]:
    """Check a process's kind and its parameters against the kind's specs."""
    spec = registry.process_kind(process.kind)
    if spec is None:
        return [
            error(
                "process.unregistered_kind",
                f"process kind {process.kind!r} is not registered",
                process.id,
            )
        ]
    return _check_values(process.parameters, spec.parameters, "process", process.id, process.id)


def _check_port(port: Port, owner: Component, registry: PackRegistry) -> list[Finding]:
    spec = registry.port_type(port.port_type)
    where = f"port {port.id} of {owner.id}"
    if spec is None:
        return [
            error(
                "port.unregistered_type",
                f"{where}: port type {port.port_type!r} is not registered",
                owner.id,
                port_ids=(port.id,),
            )
        ]
    return _check_values(port.properties, spec.properties, "port", where, owner.id, port.id)


def _check_values(
    values: Mapping[str, Parameter],
    specs: Mapping[str, PropertySpec],
    prefix: str,
    where: str,
    node_id: str,
    port_id: str | None = None,
) -> list[Finding]:
    """Check parameters or port properties against registered specs."""
    findings: list[Finding] = []
    port_ids = (port_id,) if port_id else ()
    for name, spec in specs.items():
        if name not in values:
            if spec.required:
                findings.append(
                    error(
                        f"{prefix}.missing_value",
                        f"{where}: {name!r} is required",
                        node_id,
                        port_ids=port_ids,
                    )
                )
            continue
        value = values[name].value
        if not _has_kind(value, spec):
            findings.append(
                error(
                    f"{prefix}.value_type",
                    f"{where}: {name!r} must be a {spec.kind}, got {value!r}",
                    node_id,
                    port_ids=port_ids,
                )
            )
        elif spec.dimension is not None and not _has_dimension(value, spec.dimension):
            findings.append(
                error(
                    f"{prefix}.value_dimension",
                    f"{where}: {name!r} must be a {spec.dimension}, got {value}",
                    node_id,
                    port_ids=port_ids,
                )
            )
    for name in sorted(values.keys() - specs.keys()):
        findings.append(
            warning(
                f"{prefix}.unknown_value",
                f"{where}: {name!r} is not in the spec",
                node_id,
                port_ids=port_ids,
            )
        )
    return findings


def _has_dimension(value: object, dimension: str) -> bool:
    """A quantity, or both bounds of a valid range, have ``dimension``."""
    if isinstance(value, Quantity):
        return check_dimension(value, dimension)
    if isinstance(value, QuantityRange):
        # An invalid range is reported once, as parameter.range_invalid.
        return value.problem() is not None or (
            check_dimension(value.min, dimension) and check_dimension(value.max, dimension)
        )
    return True


def _has_kind(value: object, spec: PropertySpec) -> bool:
    if spec.kind == "quantity":
        return isinstance(value, Quantity)
    if spec.kind == "range":
        return isinstance(value, QuantityRange)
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
    ports = version.ports_by_id()
    uses: defaultdict[str, list[str]] = defaultdict(list)
    for connection in version.connections():
        port_ids = (connection.port_a, connection.port_b)
        missing = [p for p in port_ids if p not in owners]
        if missing:
            findings.append(
                error(
                    "connection.unknown_port",
                    f"connection {connection.id} references missing port(s) {missing}",
                    connection.id,
                    port_ids=missing,
                )
            )
            continue
        if connection.port_a == connection.port_b:
            findings.append(
                error(
                    "connection.self_loop",
                    f"connection {connection.id} connects a port to itself",
                    connection.id,
                    port_ids=port_ids,
                )
            )
            continue
        for port_id in port_ids:
            uses[port_id].append(connection.id)
        owner_a, owner_b = owners[connection.port_a], owners[connection.port_b]
        port_a, port_b = ports[connection.port_a], ports[connection.port_b]
        ids = (connection.id, owner_a.id, owner_b.id)
        type_spec = registry.connection_type(connection.connection_type)
        if type_spec is None:
            findings.append(
                error(
                    "connection.unregistered_type",
                    f"connection {connection.id}: connection type "
                    f"{connection.connection_type!r} is not registered",
                    *ids,
                    port_ids=port_ids,
                )
            )
            continue
        spec_a, spec_b = registry.port_type(port_a.port_type), registry.port_type(port_b.port_type)
        if spec_a is None or spec_b is None:
            continue  # already reported as port.unregistered_type
        for port, owner in ((port_a, owner_a), (port_b, owner_b)):
            findings += _missing_coupled_properties(
                connection.id, type_spec.coupled_properties, port, owner
            )
        if spec_a.domain != spec_b.domain:
            findings.append(
                error(
                    "connection.domain_mismatch",
                    f"connection {connection.id} links a {spec_a.domain} port to a "
                    f"{spec_b.domain} port",
                    *ids,
                    port_ids=port_ids,
                )
            )
            continue
        if spec_a.domain not in type_spec.domains:
            findings.append(
                error(
                    "connection.domain_not_allowed",
                    f"connection {connection.id}: a {connection.connection_type} connection "
                    f"may not join {spec_a.domain} ports",
                    *ids,
                    port_ids=port_ids,
                )
            )
            continue
        if {port_a.id, port_b.id} & invalid_ports:
            continue
        for registered in registry.rules_for(port_a.port_type, port_b.port_type):
            flip = port_a.port_type != registered.port_type_a
            context = ConnectionContext(
                version=version,
                connection=connection,
                connection_type=type_spec,
                port_a=port_b if flip else port_a,
                port_b=port_a if flip else port_b,
                component_a=owner_b if flip else owner_a,
                component_b=owner_a if flip else owner_b,
                spec_a=spec_b if flip else spec_a,
                spec_b=spec_a if flip else spec_b,
            )
            results = _run_pack_code(
                registry,
                registered.pack,
                registered.name,
                partial(registered.rule, context),
                ids,
                port_ids,
            )
            findings += [_tagged(f, ids, port_ids) for f in results]
    findings += _check_max_connections(uses, owners, ports, registry)
    return findings


def _check_max_connections(
    uses: Mapping[str, list[str]],
    owners: Mapping[str, Component],
    ports: Mapping[str, Port],
    registry: PackRegistry,
) -> list[Finding]:
    findings: list[Finding] = []
    for port_id, connection_ids in uses.items():
        spec = registry.port_type(ports[port_id].port_type)
        limit = spec.max_connections if spec else None
        if limit is not None and len(connection_ids) > limit:
            findings.append(
                error(
                    "port.max_connections",
                    f"port {port_id} of {owners[port_id].id} is used by "
                    f"{len(connection_ids)} connections; its type allows {limit}",
                    owners[port_id].id,
                    *connection_ids,
                    port_ids=(port_id,),
                )
            )
    return findings


def _check_nets(
    version: ProjectVersion, registry: PackRegistry, invalid_ports: set[str]
) -> list[Finding]:
    findings: list[Finding] = []
    owners = version.port_owners()
    ports = version.ports_by_id()
    nets_of: defaultdict[str, list[str]] = defaultdict(list)
    for net in version.nets():
        type_spec = registry.net_type(net.net_type)
        if type_spec is None:
            findings.append(
                error(
                    "net.unregistered_type",
                    f"net {net.id}: net type {net.net_type!r} is not registered",
                    net.id,
                )
            )
        valid = type_spec is not None
        members: list[NetPort] = []
        for port_id, count in Counter(net.port_ids).items():
            if count > 1:
                findings.append(
                    error(
                        "net.duplicate_member",
                        f"net {net.id} lists port {port_id} {count} times",
                        net.id,
                        port_ids=(port_id,),
                    )
                )
                valid = False
            if port_id not in owners:
                findings.append(
                    error(
                        "net.unknown_port",
                        f"net {net.id} references missing port {port_id}",
                        net.id,
                        port_ids=(port_id,),
                    )
                )
                valid = False
                continue
            nets_of[port_id].append(net.id)
            port, owner = ports[port_id], owners[port_id]
            port_spec = registry.port_type(port.port_type)
            if type_spec is not None and port.port_type not in type_spec.member_port_types:
                findings.append(
                    error(
                        "net.member_type_not_allowed",
                        f"net {net.id}: a {net.net_type} net may not include port {port_id} "
                        f"of type {port.port_type}",
                        net.id,
                        owner.id,
                        port_ids=(port_id,),
                    )
                )
                valid = False
            if port_spec is None or port_id in invalid_ports:
                valid = False
            else:
                members.append(
                    NetPort(port=port, component=owner, spec=port_spec, role=net.role_of(port_id))
                )
        if type_spec is not None:
            role_findings = _check_net_roles(net, type_spec, ports)
            if role_findings:
                valid = False
            findings += role_findings
            for member in members:
                findings += _missing_coupled_properties(
                    net.id, type_spec.coupled_properties, member.port, member.component
                )
        if valid and type_spec is not None and type_spec.validator is not None:
            context = NetContext(
                version=version, net=net, net_type=type_spec, members=tuple(members)
            )
            results = _run_pack_code(
                registry,
                type_spec.pack,
                f"{net.net_type} validator",
                partial(type_spec.validator, context),
                (net.id,),
            )
            findings += [_tagged(f, (net.id,), ()) for f in results]
    for port_id, net_ids in nets_of.items():
        unique = sorted(set(net_ids))
        if len(unique) > 1:
            findings.append(
                error(
                    "port.multiple_nets",
                    f"port {port_id} of {owners[port_id].id} is in {len(unique)} nets {unique}",
                    owners[port_id].id,
                    *unique,
                    port_ids=(port_id,),
                )
            )
    return findings


def _check_net_roles(net: Net, type_spec: NetTypeSpec, ports: Mapping[str, Port]) -> list[Finding]:
    """Check member roles against the net type's declared roles (ADR-0009 decision 3)."""
    findings: list[Finding] = []
    roles = type_spec.roles
    first = {m.port_id: m for m in reversed(net.members)}  # first entry of each port wins
    members = [first[p] for p in dict.fromkeys(net.port_ids)]
    if not roles:
        given = [m.port_id for m in members if m.role is not None]
        if given:
            findings.append(
                error(
                    "net.role_not_allowed",
                    f"net {net.id}: a {net.net_type} net has no roles, but member(s) "
                    f"{given} have one",
                    net.id,
                    port_ids=given,
                )
            )
        return findings
    missing = [m.port_id for m in members if m.role is None]
    if missing:
        findings.append(
            error(
                "net.role_missing",
                f"net {net.id}: member(s) {missing} need a role, one of {sorted(roles)}",
                net.id,
                port_ids=missing,
            )
        )
    unknown = [m for m in members if m.role is not None and m.role not in roles]
    for member in unknown:
        findings.append(
            error(
                "net.role_unknown",
                f"net {net.id}: role {member.role!r} of {member.port_id} is not a role of "
                f"{net.net_type} (roles: {sorted(roles)})",
                net.id,
                port_ids=(member.port_id,),
            )
        )
    for member in members:
        spec = roles.get(member.role or "")
        port = ports.get(member.port_id)
        if spec is None or spec.port_types is None or port is None:
            continue
        if port.port_type not in spec.port_types:
            findings.append(
                error(
                    "net.role_port_type",
                    f"net {net.id}: port {member.port_id} of type {port.port_type} may not "
                    f"be {member.role!r} (allowed: {sorted(spec.port_types)})",
                    net.id,
                    port_ids=(member.port_id,),
                )
            )
    for name, spec in roles.items():
        with_role = [m.port_id for m in members if m.role == name]
        count = len(with_role)
        if count >= spec.min_members and (spec.max_members is None or count <= spec.max_members):
            continue
        allowed = f"{spec.min_members}..{'' if spec.max_members is None else spec.max_members}"
        findings.append(
            error(
                "net.role_count",
                f"net {net.id}: role {name!r} has {count} member(s), allowed {allowed}",
                net.id,
                port_ids=with_role,
            )
        )
    return findings


def _missing_coupled_properties(
    link_id: str, coupled: Iterable[str], port: Port, owner: Component
) -> list[Finding]:
    """Warn when a port on a coupled connection or net lacks one of its coupled properties.

    Coupled property names are a pack convention: both sides must use the same name, or a
    change on this port can never cross the link.
    """
    return [
        warning(
            "connection.coupled_property_missing",
            f"{link_id} is coupled on {name!r}, but port {port.id} of {owner.id} has no "
            f"{name!r} property",
            link_id,
            owner.id,
            port_ids=(port.id,),
        )
        for name in sorted(coupled)
        if name not in port.properties
    ]


def _tagged(finding: Finding, node_ids: Iterable[str], port_ids: Iterable[str]) -> Finding:
    """Add the IDs of the connection or net a pack rule ran on to its finding."""
    extra_nodes = [i for i in node_ids if i not in finding.node_ids]
    extra_ports = [i for i in port_ids if i not in finding.port_ids]
    return finding.model_copy(
        update={
            "node_ids": (*extra_nodes, *finding.node_ids),
            "port_ids": (*finding.port_ids, *extra_ports),
        }
    )


def _check_requirement(requirement: Requirement, nodes: Mapping[str, Node]) -> list[Finding]:
    """Check that a requirement's subject exists and, with a target, evaluate it."""
    subject = requirement.subject
    if subject is None:
        return []
    req_id = requirement.id
    node = nodes.get(subject.node_id)
    if node is None:
        return [
            error(
                "requirement.subject_missing",
                f"requirement {req_id}: subject node {subject.node_id} does not exist",
                req_id,
            )
        ]
    if subject.parameter is not None:
        parameter = node.parameters.get(subject.parameter)
    else:
        port = node.port(subject.port_id or "") if isinstance(node, Component) else None
        if port is None:
            return [
                error(
                    "requirement.subject_missing",
                    f"requirement {req_id}: {subject.node_id} has no port {subject.port_id}",
                    req_id,
                    node.id,
                    port_ids=(subject.port_id or "",),
                )
            ]
        parameter = port.properties.get(subject.property or "")
    ids = (req_id, node.id)
    port_ids = (subject.port_id,) if subject.port_id else ()
    if parameter is None:
        return [
            info(
                "requirement.unevaluable",
                f"requirement {req_id}: {subject} has no value",
                *ids,
                port_ids=port_ids,
            )
        ]
    if requirement.target is None:
        return []
    value = parameter.value
    if isinstance(value, QuantityRange):
        return _check_range_requirement(requirement, value, ids, port_ids)
    if isinstance(value, bool) or not isinstance(value, Quantity | int | float):
        return [
            error(
                "requirement.not_a_quantity",
                f"requirement {req_id}: {subject} is {value!r}, not a quantity",
                *ids,
                port_ids=port_ids,
            )
        ]
    quantity = value if isinstance(value, Quantity) else Quantity(value=value, unit="")
    target = requirement.target
    bounds = [target.value] if isinstance(target, ValueTarget) else [target.min, target.max]
    if not all(same_dimension(quantity, b) for b in bounds if b is not None):
        return [
            error(
                "requirement.dimension_mismatch",
                f"requirement {req_id}: {subject} is {quantity}, which cannot be compared "
                f"with {target}",
                *ids,
                port_ids=port_ids,
            )
        ]
    if _meets(quantity, target):
        return []
    return [
        warning(
            "requirement.unmet",
            f"requirement {req_id}: {subject} is {quantity}, target {target}",
            *ids,
            port_ids=port_ids,
        )
    ]


def _check_range_requirement(
    requirement: Requirement,
    subject_range: QuantityRange,
    ids: tuple[str, ...],
    port_ids: tuple[str, ...],
) -> list[Finding]:
    """Evaluate a requirement whose subject is a range (ADR-0011 decision 3)."""
    req_id, subject, target = requirement.id, requirement.subject, requirement.target
    assert target is not None
    if subject_range.problem() is not None:
        return [
            info(
                "requirement.unevaluable",
                f"requirement {req_id}: {subject} is not a valid range",
                *ids,
                port_ids=port_ids,
            )
        ]
    bounds = [target.value] if isinstance(target, ValueTarget) else [target.min, target.max]
    if not all(same_dimension(subject_range.min, b) for b in bounds if b is not None):
        return [
            error(
                "requirement.dimension_mismatch",
                f"requirement {req_id}: {subject} is {subject_range}, which cannot be "
                f"compared with {target}",
                *ids,
                port_ids=port_ids,
            )
        ]
    if _range_meets(subject_range, target):
        return []
    return [
        warning(
            "requirement.unmet",
            f"requirement {req_id}: {subject} is {subject_range}, target {target}",
            *ids,
            port_ids=port_ids,
        )
    ]


def _range_meets(subject: QuantityRange, target: ValueTarget | RangeTarget) -> bool:
    """A range target must contain the subject range; ``lt``/``le`` compare its max,
    ``gt``/``ge`` its min, and ``eq`` needs both bounds equal to the target."""
    if isinstance(target, RangeTarget):
        return (
            target.min is None
            or _meets(subject.min, ValueTarget(value=target.min, comparison="ge"))
        ) and (
            target.max is None
            or _meets(subject.max, ValueTarget(value=target.max, comparison="le"))
        )
    if target.comparison in ("lt", "le"):
        return _meets(subject.max, target)
    if target.comparison in ("gt", "ge"):
        return _meets(subject.min, target)
    return _meets(subject.min, target) and _meets(subject.max, target)


def _meets(quantity: Quantity, target: ValueTarget | RangeTarget) -> bool:
    """Compare magnitudes through pint, in the target's units."""
    if isinstance(target, RangeTarget):
        low, high = target.min, target.max
        return (low is None or _meets(quantity, ValueTarget(value=low, comparison="ge"))) and (
            high is None or _meets(quantity, ValueTarget(value=high, comparison="le"))
        )
    goal = target.value.to_pint()
    actual = quantity.to_pint().to(goal.units).magnitude
    expected = goal.magnitude
    equal = math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-12)
    return {
        "lt": actual < expected and not equal,
        "le": actual <= expected or equal,
        "eq": equal,
        "ge": actual >= expected or equal,
        "gt": actual > expected and not equal,
    }[target.comparison]
