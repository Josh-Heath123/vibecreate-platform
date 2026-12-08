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
from vibecreate.core.model.nodes import Connection, Domain, Node, Parameter, ParameterValue, Port
from vibecreate.core.model.project import ProjectVersion, empty_version
from vibecreate.core.model.units import Quantity
from vibecreate.core.packs.registry import PackRegistry

DOMAINS: dict[str, Domain] = {
    "mechanical": "mechanical",
    "electrical": "electrical",
    "data": "data",
}


def q(value: float, unit: str) -> Quantity:
    """Return a quantity."""
    return Quantity(value=value, unit=unit)


def params(**values: ParameterValue) -> dict[str, Parameter]:
    """Return a parameter dict from keyword arguments."""
    return {name: Parameter(name=name, value=value) for name, value in values.items()}


def port(port_id: str, port_type: str, name: str = "", **properties: ParameterValue) -> Port:
    """Return a port; its domain is the first segment of ``port_type``."""
    return Port(
        id=port_id,
        name=name or port_id.removeprefix("prt_"),
        port_type=port_type,
        domain=DOMAINS[port_type.split(".")[0]],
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


def edge(type_: EdgeType, source: str, target: str) -> Edge:
    """Return an edge whose ID is derived from its ends and type."""
    return Edge(id=f"edg_{source}__{type_}__{target}", type=type_, source=source, target=target)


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

    Raises ``AssertionError`` with the findings if any change set is rejected.
    """
    versions = [empty_version(project_id)]
    for change_set in change_sets:
        result: ApplyResult = apply_change_set(versions[-1], change_set, registry)
        if result.version is None:
            lines = "\n".join(f"  {f.code}: {f.message}" for f in result.findings)
            raise AssertionError(f"change set {change_set.id} rejected:\n{lines}")
        versions.append(result.version)
    return versions
