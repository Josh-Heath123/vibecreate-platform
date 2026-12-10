"""Typed net member roles (ADR-0009), on a fixture net type that is not electrical.

A shared shaft links rotating parts: exactly one ``driver`` (a motor output) turns it and
any number of ``driven`` parts; only a motor output may drive. Core knows nothing of
buses or shafts: it checks role names, port types and counts only.
"""

from __future__ import annotations

import pytest

from fixtures.builders import members
from vibecreate.core.model.changes import ChangeSet, UpdateNode, apply_change_set, describe, diff
from vibecreate.core.model.nodes import Component, Net, NetMember, Node, Port
from vibecreate.core.model.project import ProjectVersion, validate
from vibecreate.core.packs.registry import (
    NetContext,
    NetRoleSpec,
    PackRegistry,
    RegistryError,
)
from vibecreate.core.validation.findings import Finding

MOTOR = "mechanical.motor_output"
HUB = "mechanical.hub"
SHAFT = "mechanical.shared_shaft"
GROUP = "mechanical.group"

seen: list[NetContext] = []


def shaft_validator(ctx: NetContext) -> list[Finding]:
    seen.append(ctx)
    return []


@pytest.fixture
def shaft_registry() -> PackRegistry:
    seen.clear()
    registry = PackRegistry(strict=True)
    pack = registry.for_pack("shafts")
    pack.component_kind("part")
    pack.port_type(MOTOR, "mechanical")
    pack.port_type(HUB, "mechanical")
    pack.net_type(
        SHAFT,
        [MOTOR, HUB],
        validator=shaft_validator,
        roles={
            "driver": NetRoleSpec(port_types=frozenset({MOTOR}), min_members=1, max_members=1),
            "driven": NetRoleSpec(),
        },
    )
    pack.net_type(GROUP, [HUB], validator=shaft_validator)
    return registry


def part(node_id: str, *ports: Port) -> Component:
    return Component(id=node_id, name=node_id, kind="part", ports=ports)


def parts() -> tuple[Component, ...]:
    return (
        part(
            "cmp_motor",
            Port(id="prt_motor", name="out", port_type=MOTOR),
            Port(id="prt_motor_2", name="out 2", port_type=MOTOR),
        ),
        part("cmp_gear", Port(id="prt_gear", name="hub", port_type=HUB)),
        part("cmp_wheel", Port(id="prt_wheel", name="hub", port_type=HUB)),
    )


def shaft(*net_members: NetMember, net_type: str = SHAFT) -> Net:
    return Net(id="net_shaft", name="shaft", net_type=net_type, members=net_members)


GOOD = (
    NetMember(port_id="prt_motor", role="driver"),
    NetMember(port_id="prt_gear", role="driven"),
    NetMember(port_id="prt_wheel", role="driven"),
)


def version(*nodes: Node) -> ProjectVersion:
    return ProjectVersion(project_id="p", nodes=(*parts(), *nodes))


def found(findings: list[Finding]) -> list[tuple[str, tuple[str, ...], tuple[str, ...]]]:
    return [(f.code, f.node_ids, f.port_ids) for f in findings]


def test_a_net_with_valid_roles_has_no_findings_and_its_validator_sees_the_roles(
    shaft_registry: PackRegistry,
) -> None:
    assert validate(version(shaft(*GOOD)), shaft_registry) == []

    (ctx,) = seen
    assert [m.port.id for m in ctx.members_with_role("driver")] == ["prt_motor"]
    assert [m.port.id for m in ctx.members_with_role("driven")] == ["prt_gear", "prt_wheel"]
    assert [m.component.id for m in ctx.members_with_role("driven")] == ["cmp_gear", "cmp_wheel"]
    assert ctx.role_of("prt_wheel") == "driven"
    assert ctx.role_of("prt_nothing") is None
    assert ctx.members_with_role("brake") == ()


def test_the_net_node_answers_role_questions_without_a_registry() -> None:
    net = shaft(*GOOD)

    assert net.port_ids == ("prt_motor", "prt_gear", "prt_wheel")
    assert net.ports_with_role("driven") == ("prt_gear", "prt_wheel")
    assert net.role_of("prt_motor") == "driver"
    assert net.role_of("prt_nothing") is None


def test_role_missing(shaft_registry: PackRegistry) -> None:
    net = shaft(GOOD[0], GOOD[1], NetMember(port_id="prt_wheel"))

    assert found(validate(version(net), shaft_registry)) == [
        ("net.role_missing", ("net_shaft",), ("prt_wheel",))
    ]
    assert seen == []  # the net validator does not run on a net with role errors


def test_role_unknown(shaft_registry: PackRegistry) -> None:
    net = shaft(GOOD[0], GOOD[1], NetMember(port_id="prt_wheel", role="brake"))

    assert found(validate(version(net), shaft_registry)) == [
        ("net.role_unknown", ("net_shaft",), ("prt_wheel",))
    ]


def test_role_not_allowed_on_a_net_type_without_roles(shaft_registry: PackRegistry) -> None:
    net = shaft(
        NetMember(port_id="prt_gear", role="driven"),
        NetMember(port_id="prt_wheel"),
        net_type=GROUP,
    )

    assert found(validate(version(net), shaft_registry)) == [
        ("net.role_not_allowed", ("net_shaft",), ("prt_gear",))
    ]
    plain = shaft(*members("prt_gear", "prt_wheel"), net_type=GROUP)
    assert validate(version(plain), shaft_registry) == []


def test_role_port_type(shaft_registry: PackRegistry) -> None:
    net = shaft(
        NetMember(port_id="prt_motor", role="driven"),
        NetMember(port_id="prt_gear", role="driver"),
        GOOD[2],
    )

    assert found(validate(version(net), shaft_registry)) == [
        ("net.role_port_type", ("net_shaft",), ("prt_gear",))
    ]


def test_role_count(shaft_registry: PackRegistry) -> None:
    two_drivers = shaft(*GOOD, NetMember(port_id="prt_motor_2", role="driver"))
    no_driver = shaft(*GOOD[1:])

    assert found(validate(version(two_drivers), shaft_registry)) == [
        ("net.role_count", ("net_shaft",), ("prt_motor", "prt_motor_2"))
    ]
    assert found(validate(version(no_driver), shaft_registry)) == [
        ("net.role_count", ("net_shaft",), ())
    ]


def test_role_registration_errors() -> None:
    pack = PackRegistry().for_pack("a")
    pack.port_type(MOTOR, "mechanical")

    with pytest.raises(RegistryError, match="not member port types"):
        pack.net_type(SHAFT, [MOTOR], roles={"driver": NetRoleSpec(port_types=frozenset({HUB}))})
    with pytest.raises(RegistryError, match="greater than max_members"):
        pack.net_type(SHAFT, [MOTOR], roles={"driver": NetRoleSpec(min_members=2, max_members=1)})


def test_members_round_trip_as_json_objects() -> None:
    v = version(shaft(*GOOD))
    dumped = v.model_dump(mode="json")
    net = next(n for n in dumped["nodes"] if n["id"] == "net_shaft")

    assert net["members"][0] == {"port_id": "prt_motor", "role": "driver"}
    assert ProjectVersion.model_validate_json(v.model_dump_json()) == v
    with pytest.raises(ValueError):
        Net.model_validate(
            {"id": "net_x", "name": "x", "net_type": SHAFT, "members": ["prt_a", "prt_b"]}
        )


def test_a_role_change_is_a_stamped_net_change_shown_in_diff_and_describe(
    shaft_registry: PackRegistry,
) -> None:
    before = version(shaft(*GOOD, NetMember(port_id="prt_motor_2", role="driven")))
    assert validate(before, shaft_registry) == []
    swapped = shaft(
        NetMember(port_id="prt_motor", role="driven"),
        *GOOD[1:],
        NetMember(port_id="prt_motor_2", role="driver"),
    )
    change_set = ChangeSet(
        id="cs_swap",
        author="user",
        summary="swap",
        operations=(UpdateNode(node=swapped, reason="the other motor drives"),),
    )

    text = describe(change_set, before)
    result = apply_change_set(before, change_set, shaft_registry)

    assert text.splitlines() == [
        '~ Net net_shaft "shaft" (mechanical.shared_shaft) -- the other motor drives',
        "  ~ net_shaft.members[prt_motor].role: driver -> driven",
        "  ~ net_shaft.members[prt_motor_2].role: driven -> driver",
    ]
    assert result.version is not None
    net = result.version.node("net_shaft")
    assert net is not None and net.updated_in == result.version.version == 1
    assert isinstance(net, Net) and net.role_of("prt_motor_2") == "driver"


def test_diff_reports_added_and_removed_members_and_order_changes() -> None:
    before = version(shaft(*GOOD))
    after_added = version(shaft(*GOOD[:2]))
    reordered = version(shaft(GOOD[0], GOOD[2], GOOD[1]))

    (removed,) = diff(before, after_added).changed_nodes
    (order,) = diff(before, reordered).changed_nodes

    assert [(c.label(), c.before, c.after) for c in removed.changes] == [
        ("members[prt_wheel]", GOOD[2], None)
    ]
    assert [c.label() for c in order.changes] == ["members"]
