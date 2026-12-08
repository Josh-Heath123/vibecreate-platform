from collections import Counter

import pytest

from fixtures import r1_enclosure, r2_data_logger, r3_pan_tilt
from fixtures.builders import apply_all
from vibecreate.core.model.nodes import Connection
from vibecreate.core.model.project import ProjectVersion, validate
from vibecreate.core.packs.registry import PackRegistry

PRODUCTS = {"r1": r1_enclosure, "r2": r2_data_logger, "r3": r3_pan_tilt}


def connection_domain(
    version: ProjectVersion, connection: Connection, registry: PackRegistry
) -> str:
    """The domain of a connection's ports, from the registry (ports do not store it)."""
    port = version.ports_by_id()[connection.port_a]
    spec = registry.port_type(port.port_type)
    assert spec is not None
    return spec.domain


def type_counts(version: ProjectVersion) -> Counter[str]:
    return Counter(n.type for n in version.nodes)


@pytest.mark.parametrize("name", PRODUCTS)
def test_builds_from_empty_through_change_sets_only(name: str, registry: PackRegistry) -> None:
    module = PRODUCTS[name]
    change_sets = module.change_sets()

    versions = apply_all(module.PROJECT_ID, change_sets, registry)

    assert versions[0].nodes == () and versions[0].edges == ()
    assert [v.version for v in versions] == list(range(len(change_sets) + 1))
    assert [v.change_set_id for v in versions[1:]] == [cs.id for cs in change_sets]
    assert [v.parent_version for v in versions[1:]] == list(range(len(change_sets)))


@pytest.mark.parametrize("name", PRODUCTS)
def test_validates_with_no_findings(
    name: str, registry: PackRegistry, request: pytest.FixtureRequest
) -> None:
    product: ProjectVersion = request.getfixturevalue(name)

    assert validate(product, registry) == []


def test_r1_content(r1: ProjectVersion, registry: PackRegistry) -> None:
    kinds = Counter(c.kind for c in r1.components())

    assert type_counts(r1) == {
        "requirement": 3,
        "function": 3,
        "component": 14,
        "connection": 16,
        "process": 2,
        "instruction": 3,
        "test": 1,
    }
    assert kinds == {
        "purchased_part.board": 1,
        "purchased_part.display": 1,
        "purchased_part.button": 2,
        "printed_part": 2,
        "purchased_part.screw": 4,
        "purchased_part.heat_set_insert": 4,
    }
    assert len(r1.edges) == 26
    assert {connection_domain(r1, c, registry) for c in r1.connections()} == {"mechanical"}
    assert Counter(c.connection_type for c in r1.connections()) == {
        "mechanical.fastened": 8,
        "mechanical.press_fit": 4,
        "mechanical.panel_mount": 3,
        "mechanical.snap_fit": 1,
    }


def test_r2_content(r2: ProjectVersion, registry: PackRegistry) -> None:
    nets = {n.id: (n.net_type, len(n.members)) for n in r2.nets()}

    assert type_counts(r2) == {
        "requirement": 3,
        "function": 4,
        "component": 11,
        "net": 4,
        "connection": 4,
        "process": 2,
        "instruction": 3,
        "test": 1,
    }
    assert nets == {
        "net_i2c": ("electrical.i2c_bus", 4),
        "net_5v": ("electrical.power_rail", 2),
        "net_3v3": ("electrical.power_rail", 6),
        "net_gnd": ("electrical.ground_net", 7),
    }
    assert Counter(connection_domain(r2, c, registry) for c in r2.connections()) == {
        "electrical": 1,
        "data": 1,
        "mechanical": 2,
    }
    addresses = {
        p.id: p.properties["address"].value
        for c in r2.components()
        for p in c.ports
        if p.port_type == "electrical.i2c_target"
    }
    assert addresses == {"prt_sensor_i2c": 0x44, "prt_rtc_i2c": 0x68, "prt_display_i2c": 0x3C}
    assert len(r2.edges) == 29
    # Every requirement has a subject and is evaluated (met): no findings at all.
    assert validate(r2, registry) == []


def test_r3_content(r3: ProjectVersion, registry: PackRegistry) -> None:
    domains = Counter(connection_domain(r3, c, registry) for c in r3.connections())

    assert type_counts(r3) == {
        "requirement": 4,
        "function": 3,
        "subsystem": 3,
        "component": 9,
        "connection": 13,
        "process": 3,
        "decision": 1,
        "issue": 1,
        "instruction": 4,
        "test": 2,
    }
    assert domains == {"mechanical": 4, "electrical": 8, "data": 1}
    assert len(r3.edges) == 51
