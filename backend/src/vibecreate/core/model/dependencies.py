"""Change impact: which nodes may be stale after some nodes change.

The walk starts from a set of changed nodes, each with the names of the port properties
that changed (:class:`NodeChange`), and follows these rules:

1. Dependency edges (see :data:`~vibecreate.core.model.edges.EDGE_RULES`): if X is changed
   or affected, every node whose dependency edge targets X is affected, transitively.
2. Connections and nets touching a *changed* component: the Connection/Net node and the
   components on the other side are affected.
3. Those components are also treated as *changed* (so the walk continues across their
   connections) only if the connection or net type is ``coupled`` and one of its
   ``coupled_properties`` changed; the changed set carried forward is that intersection.
   Otherwise the connection is a boundary: the walk stops there except for dependency
   edges. Unregistered connection and net types are boundaries.

   What "changed" means on a link depends on what is known about the changed node. If
   its :class:`NodeChange` names ``changed_ports``, only the properties of its ports *on
   that link* count, so a change to one port couples only across that port's links. A
   node reached through coupling, or given without ``changed_ports``, is changed as a
   whole (the component-level approximation): its changed properties count on every link.
4. A changed Connection or Net node affects the components it links (it does not make
   them changed).

The walk is pure and cycle-safe. The nodes passed in as changed are not in the result
of :func:`affected_by`; nodes that became changed through coupling are.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from vibecreate.core.model.changes import diff
from vibecreate.core.model.edges import DEPENDENCY_EDGE_TYPES
from vibecreate.core.model.frozen import FrozenDict
from vibecreate.core.model.nodes import Component, Connection, Net
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.registry import PackRegistry


@dataclass(frozen=True)
class NodeChange:
    """A changed node and the names of its port properties whose values changed.

    ``changed_ports`` maps port IDs to the names of their changed properties. When it is
    given, ``changed_properties`` is their union (filled in if omitted) and coupling is
    per port. Without it, ``changed_properties`` applies to every port of the node.
    """

    node_id: str
    changed_properties: frozenset[str] = frozenset()
    changed_ports: FrozenDict[str, frozenset[str]] = field(default_factory=FrozenDict)

    def __post_init__(self) -> None:
        if not self.changed_ports:
            return
        union = frozenset().union(*self.changed_ports.values())
        if not self.changed_properties:
            object.__setattr__(self, "changed_properties", union)
        elif self.changed_properties != union:
            raise ValueError("changed_properties must be the union of changed_ports")


@dataclass(frozen=True)
class Impact:
    """The result of the walk.

    ``changed`` maps every changed node (given or reached through a coupled link) to its
    changed port property names. ``affected`` holds every other reached node.
    """

    changed: FrozenDict[str, frozenset[str]]
    affected: frozenset[str]


def changes_between(before: ProjectVersion, after: ProjectVersion) -> list[NodeChange]:
    """Return one :class:`NodeChange` per node added, removed or changed from ``before``.

    ``changed_ports`` holds, per port (matched by ID), the names of the properties whose
    value differs; every property of an added or removed port counts as changed.
    ``changed_properties`` is their union. ``created_in``/``updated_in`` are ignored.
    """
    version_diff = diff(before, after)
    changes = [NodeChange(node_id) for node_id in version_diff.added_nodes]
    changes += [NodeChange(node_id) for node_id in version_diff.removed_nodes]
    old_nodes, new_nodes = before.nodes_by_id(), after.nodes_by_id()
    for node_diff in version_diff.changed_nodes:
        ports: defaultdict[str, set[str]] = defaultdict(set)
        for change in node_diff.changes:
            path = change.path
            if path[0] == "ports" and len(path) == 4:
                ports[path[1]].add(path[3])
            elif path[0] == "ports" and len(path) == 2:
                for node in (old_nodes[node_diff.node_id], new_nodes[node_diff.node_id]):
                    port = node.port(path[1]) if isinstance(node, Component) else None
                    if port is not None and port.properties:
                        ports[path[1]].update(port.properties)
        changes.append(
            NodeChange(
                node_diff.node_id,
                changed_ports=FrozenDict({p: frozenset(n) for p, n in ports.items()}),
            )
        )
    return changes


def affected_by(
    version: ProjectVersion,
    changes: Iterable[NodeChange | str],
    registry: PackRegistry,
) -> set[str]:
    """Return the IDs of every node that may be stale after ``changes``.

    ``changes`` are :class:`NodeChange` objects or plain node IDs (no port property
    changed). Unknown IDs are ignored. ``registry`` supplies connection and net types.
    """
    result = impact(version, changes, registry)
    given = {c if isinstance(c, str) else c.node_id for c in changes}
    return (set(result.changed) | result.affected) - given


def impact(
    version: ProjectVersion,
    changes: Iterable[NodeChange | str],
    registry: PackRegistry,
) -> Impact:
    """Walk the graph from ``changes``; see the module docstring for the rules."""
    nodes = version.nodes_by_id()
    dependents: defaultdict[str, set[str]] = defaultdict(set)
    for edge in version.edges:
        if edge.type in DEPENDENCY_EDGE_TYPES:
            dependents[edge.target].add(edge.source)

    owners = version.port_owners()
    links_of: defaultdict[str, list[Connection | Net]] = defaultdict(list)
    links: list[Connection | Net] = [*version.connections(), *version.nets()]
    for link in links:
        for owner in {owners[p].id for p in _ports(link) if p in owners}:
            links_of[owner].append(link)

    changed: dict[str, frozenset[str]] = {}
    affected: set[str] = set()
    # (node ID, changed properties or None if only affected, per-port changes if known)
    queue: deque[tuple[str, frozenset[str] | None, Mapping[str, frozenset[str]] | None]]
    queue = deque()

    def mark_changed(
        node_id: str,
        properties: frozenset[str],
        ports: Mapping[str, frozenset[str]] | None = None,
    ) -> None:
        known = changed.get(node_id)
        if known is None or not properties <= known:
            changed[node_id] = (known or frozenset()) | properties
            queue.append((node_id, properties, ports))

    def mark_affected(node_id: str) -> None:
        if node_id not in affected and node_id not in changed:
            affected.add(node_id)
            queue.append((node_id, None, None))

    for change in changes:
        node_change = NodeChange(change) if isinstance(change, str) else change
        if node_change.node_id in nodes:
            mark_changed(
                node_change.node_id,
                node_change.changed_properties,
                node_change.changed_ports or None,
            )

    while queue:
        node_id, properties, changed_ports = queue.popleft()
        for dependent in dependents[node_id]:
            mark_affected(dependent)
        if properties is None:
            continue  # affected only: the walk stops here except for dependency edges
        node = nodes[node_id]
        if isinstance(node, Connection | Net):
            for end in {owners[p].id for p in _ports(node) if p in owners}:
                mark_affected(end)
            continue
        for link in links_of[node_id]:
            mark_affected(link.id)
            spec = (
                registry.connection_type(link.connection_type)
                if isinstance(link, Connection)
                else registry.net_type(link.net_type)
            )
            if changed_ports is None:
                on_link = properties
            else:
                own = [p for p in _ports(link) if p in owners and owners[p].id == node_id]
                on_link = frozenset().union(*(changed_ports.get(p, frozenset()) for p in own))
            carried = (
                on_link & spec.coupled_properties
                if spec is not None and spec.propagation == "coupled"
                else frozenset()
            )
            for other in {owners[p].id for p in _ports(link) if p in owners} - {node_id}:
                if carried:
                    affected.discard(other)
                    mark_changed(other, carried)
                else:
                    mark_affected(other)

    return Impact(changed=FrozenDict(changed), affected=frozenset(affected - changed.keys()))


def _ports(link: Connection | Net) -> tuple[str, ...]:
    return (link.port_a, link.port_b) if isinstance(link, Connection) else link.port_ids


def is_artefact_stale(version: ProjectVersion, artefact_id: str) -> bool:
    """Return True if any node the artefact was generated from changed since.

    An artefact is stale when the ``updated_in`` of any ``generated_from`` target is
    greater than that edge's ``input_version``, or when a target no longer exists.
    """
    nodes = version.nodes_by_id()
    for edge in version.edges:
        if edge.type != "generated_from" or edge.source != artefact_id:
            continue
        target = nodes.get(edge.target)
        if target is None or target.updated_in > (edge.input_version or 0):
            return True
    return False
