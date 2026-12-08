"""The dependency walk: which nodes may be stale after some nodes change.

Rules:

1. Dependency-carrying edges (see :data:`~vibecreate.core.model.edges.EDGE_RULES`): when
   an edge's target is affected, its source is affected. This is followed transitively.
2. Connections count as dependencies in both directions: when a component is affected,
   its connections and the components on their other side are affected; when a connection
   is affected, the components at both of its ends are affected.
3. A component reached only *across a connection* (rule 2) is affected, and its own
   dependents are followed by rule 1, but the walk does not cross its other connections.
   A neighbour must adapt to an interface change; whether that adaptation then affects
   the neighbour's other neighbours is decided when the neighbour itself is changed.
   Without this stop, every connected product would be wholly affected by any change.

The changed nodes themselves are not in the result.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable

from vibecreate.core.model.edges import DEPENDENCY_EDGE_TYPES
from vibecreate.core.model.nodes import Component, Connection
from vibecreate.core.model.project import ProjectVersion


def affected_by(version: ProjectVersion, changed_node_ids: Iterable[str]) -> set[str]:
    """Return the IDs of every node that may be stale after ``changed_node_ids`` change.

    Pure and cycle-safe. Unknown IDs in ``changed_node_ids`` are ignored.
    """
    nodes = version.nodes_by_id()
    dependents: defaultdict[str, set[str]] = defaultdict(set)
    for edge in version.edges:
        if edge.type in DEPENDENCY_EDGE_TYPES:
            dependents[edge.target].add(edge.source)

    owners = version.port_owners()
    connections_of: defaultdict[str, list[Connection]] = defaultdict(list)
    for connection in version.connections():
        for port_id in (connection.port_a, connection.port_b):
            if port_id in owners:
                connections_of[owners[port_id].id].append(connection)

    def ends(connection: Connection) -> set[str]:
        return {owners[p].id for p in (connection.port_a, connection.port_b) if p in owners}

    changed = {node_id for node_id in changed_node_ids if node_id in nodes}
    # Each entry is (node ID, may this node cross its connections?).
    queue: deque[tuple[str, bool]] = deque((node_id, True) for node_id in changed)
    seen: set[tuple[str, bool]] = set(queue)
    affected: set[str] = set()

    def visit(node_id: str, crosses: bool) -> None:
        affected.add(node_id)
        state = (node_id, crosses)
        if state not in seen and (node_id, True) not in seen:
            seen.add(state)
            queue.append(state)

    while queue:
        node_id, crosses = queue.popleft()
        for dependent in dependents[node_id]:
            visit(dependent, True)
        node = nodes[node_id]
        if isinstance(node, Component) and crosses:
            for connection in connections_of[node_id]:
                visit(connection.id, True)
                for neighbour in ends(connection) - {node_id}:
                    visit(neighbour, False)
        elif isinstance(node, Connection):
            for end in ends(node):
                visit(end, False)

    return affected - changed
