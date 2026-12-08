from collections import Counter

import pytest

from fixtures import r1_enclosure, r3_pan_tilt
from fixtures.builders import apply_all
from vibecreate.core.model.nodes import Connection
from vibecreate.core.model.project import ProjectVersion, validate
from vibecreate.core.packs.registry import PackRegistry

PRODUCTS = {"r1": r1_enclosure, "r3": r3_pan_tilt}


def connection_domain(version: ProjectVersion, connection: Connection) -> str:
    port = version.port_owners()[connection.port_a].port(connection.port_a)
    assert port is not None
    return port.domain


def type_counts(version: ProjectVersion) -> Counter[str]:
    return Counter(n.type for n in version.nodes)


@pytest.mark.parametrize("name", PRODUCTS)
def test_builds_from_empty_through_change_sets_only(name: str, registry: PackRegistry) -> None:
    module = PRODUCTS[name]
    change_sets = module.change_sets()

    versions = apply_all(module.PROJECT_ID, change_sets, registry)

    assert versions[0].nodes == [] and versions[0].edges == []
    assert [v.version for v in versions] == list(range(len(change_sets) + 1))
    assert [v.change_set_id for v in versions[1:]] == [cs.id for cs in change_sets]
    assert [v.parent_version for v in versions[1:]] == list(range(len(change_sets)))


@pytest.mark.parametrize("name", PRODUCTS)
def test_validates_with_no_findings(
    name: str, registry: PackRegistry, request: pytest.FixtureRequest
) -> None:
    product: ProjectVersion = request.getfixturevalue(name)

    assert validate(product, registry) == []


def test_r1_content(r1: ProjectVersion) -> None:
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
    assert {connection_domain(r1, c) for c in r1.connections()} == {"mechanical"}


def test_r3_content(r3: ProjectVersion) -> None:
    domains = Counter(connection_domain(r3, c) for c in r3.connections())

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
