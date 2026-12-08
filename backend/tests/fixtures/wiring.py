"""Helpers for tests that rewire a reference product through change sets."""

from __future__ import annotations

from vibecreate.core.model.changes import ApplyResult, ChangeSet, UpdateNode, apply_change_set
from vibecreate.core.model.nodes import Connection, Net, Node
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.registry import PackRegistry

PAN_SIGNAL = "con_mcu_gpio_18__servo_pan_signal"
"""R3's wire from the MCU to the pan servo's signal input."""


def apply_update(version: ProjectVersion, registry: PackRegistry, node: Node) -> ApplyResult:
    """Apply a change set with one UpdateNode."""
    change_set = ChangeSet(
        id=f"cs_update_{node.id}",
        author="user",
        summary=f"update {node.id}",
        operations=(UpdateNode(node=node, reason="test"),),
    )
    return apply_change_set(version, change_set, registry)


def move_wire(
    version: ProjectVersion, registry: PackRegistry, connection_id: str, mcu_port: str
) -> ApplyResult:
    """Move the MCU end (``port_a``) of a connection to ``mcu_port``."""
    wire = version.node(connection_id)
    assert isinstance(wire, Connection), connection_id
    return apply_update(version, registry, wire.model_copy(update={"port_a": mcu_port}))


def net(version: ProjectVersion, net_id: str) -> Net:
    """The net ``net_id`` of ``version``."""
    found = version.node(net_id)
    assert isinstance(found, Net), net_id
    return found
