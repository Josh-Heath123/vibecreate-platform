"""Small helpers that keep the reference fixtures readable."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from vibecreate.core.model.changes import (
    AddEdge,
    AddNode,
    ApplyResult,
    ChangeSet,
    Operation,
    apply_change_set,
)
from vibecreate.core.model.edges import Edge, EdgeType
from vibecreate.core.model.nodes import (
    Connection,
    Net,
    NetMember,
    Node,
    Parameter,
    Parameters,
    ParameterValue,
    Port,
)
from vibecreate.core.model.project import ProjectVersion, empty_version
from vibecreate.core.model.units import Quantity
from vibecreate.core.packs.registry import PackRegistry


def q(value: float, unit: str) -> Quantity:
    """Return a quantity."""
    return Quantity(value=value, unit=unit)


def params(**values: ParameterValue) -> Parameters:
    """Return a parameter mapping from keyword arguments."""
    return Parameters({name: Parameter(value=value) for name, value in values.items()})


def port(port_id: str, port_type: str, name: str = "", **properties: ParameterValue) -> Port:
    """Return a port."""
    return Port(
        id=port_id,
        name=name or port_id.removeprefix("prt_"),
        port_type=port_type,
        properties=params(**properties),
    )


def connection(port_a: str, port_b: str, connection_type: str, name: str = "") -> Connection:
    """Return a connection whose ID is derived from its ports."""
    a, b = port_a.removeprefix("prt_"), port_b.removeprefix("prt_")
    return Connection(
        id=f"con_{a}__{b}",
        name=name or f"{a} to {b}",
        port_a=port_a,
        port_b=port_b,
        connection_type=connection_type,
    )


def members(*port_ids: str, **roles: str) -> tuple[NetMember, ...]:
    """Return net members for ``port_ids`` without roles, then ``role=port_id`` pairs."""
    return (
        *(NetMember(port_id=p) for p in port_ids),
        *(NetMember(port_id=p, role=r) for r, p in roles.items()),
    )


def net(net_id: str, net_type: str, *members: str | NetMember, name: str = "") -> Net:
    """Return a net of the given member ports (a port ID is a member without a role)."""
    return Net(
        id=net_id,
        name=name or net_id.removeprefix("net_"),
        net_type=net_type,
        members=tuple(NetMember(port_id=m) if isinstance(m, str) else m for m in members),
    )


def edge(type_: EdgeType, source: str, target: str, input_version: int | None = None) -> Edge:
    """Return an edge whose ID is derived from its ends and type."""
    return Edge(
        id=f"edg_{source}__{type_}__{target}",
        type=type_,
        source=source,
        target=target,
        input_version=input_version,
    )


def add_nodes(nodes: Iterable[Node], reason: str) -> list[Operation]:
    """Return AddNode operations for ``nodes``, all with the same reason."""
    return [AddNode(node=n, reason=reason) for n in nodes]


def add_edges(edges: Iterable[Edge], reason: str) -> list[Operation]:
    """Return AddEdge operations for ``edges``, all with the same reason."""
    return [AddEdge(edge=e, reason=reason) for e in edges]


def apply_all(
    project_id: str, change_sets: Sequence[ChangeSet], registry: PackRegistry
) -> list[ProjectVersion]:
    """Apply change sets in order from an empty version; return every version (0..n).

    Raises ``AssertionError`` with the findings if any change set is rejected or leaves
    any error behind.
    """
    versions = [empty_version(project_id)]
    for change_set in change_sets:
        result: ApplyResult = apply_change_set(versions[-1], change_set, registry)
        errors = [f for f in result.findings if f.severity == "error"]
        if result.version is None or errors:
            lines = "\n".join(f"  {f.code}: {f.message}" for f in result.findings)
            raise AssertionError(f"change set {change_set.id} rejected:\n{lines}")
        versions.append(result.version)
    return versions


def replace_node(version: ProjectVersion, node: Node) -> ProjectVersion:
    """Return ``version`` with the node of the same ID replaced, without validation.

    For tests that need a version a change set would reject (a lenient helper).
    """
    nodes = tuple(node if n.id == node.id else n for n in version.nodes)
    return version.model_copy(update={"nodes": nodes, "version": version.version + 1})
