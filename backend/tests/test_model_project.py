import pytest

from vibecreate.core.model.edges import Edge
from vibecreate.core.model.nodes import (
    Component,
    Connection,
    Function,
    Node,
    Parameter,
    ParameterValue,
    Port,
    Process,
    Requirement,
)
from vibecreate.core.model.project import ProjectVersion, empty_version, validate
from vibecreate.core.model.units import Quantity
from vibecreate.core.packs.registry import PackRegistry, PropertySpec
from vibecreate.core.validation.findings import Finding, error

LENGTH = PropertySpec(kind="quantity", dimension="length")


def mm(value: float) -> Quantity:
    return Quantity(value=value, unit="mm")


def diameter_rule(a: Port, b: Port) -> list[Finding]:
    da, db = a.properties.get("diameter"), b.properties.get("diameter")
    if da and db and da.value != db.value:
        return [error("test.mismatch", "diameters differ")]
    return []


@pytest.fixture
def small_registry() -> PackRegistry:
    registry = PackRegistry()
    registry.register_component_kind("part", {"size": LENGTH})
    registry.register_process_kind("make")
    registry.register_port_type("mechanical.peg", "mechanical", {"diameter": LENGTH})
    registry.register_port_type("mechanical.hole", "mechanical", {"diameter": LENGTH})
    registry.register_port_type("data.link", "data")
    registry.register_compatibility_rule(diameter_rule)
    return registry


def peg(port_id: str, diameter: float = 3, port_type: str = "mechanical.peg") -> Port:
    return Port(
        id=port_id,
        name=port_id,
        port_type=port_type,
        domain="mechanical",
        properties={"diameter": Parameter(name="diameter", value=mm(diameter))},
    )


def part(node_id: str, *ports: Port, size: ParameterValue | None = None) -> Component:
    parameters = {"size": Parameter(name="size", value=size if size is not None else mm(10))}
    return Component(
        id=node_id, name=node_id, kind="part", parameters=parameters, ports=list(ports)
    )


def version(*nodes: Node, edges: tuple[Edge, ...] = ()) -> ProjectVersion:
    return ProjectVersion(project_id="p", nodes=list(nodes), edges=list(edges))


def codes(findings: list[Finding]) -> list[str]:
    return [f.code for f in findings]


def test_valid_version_has_no_findings(small_registry: PackRegistry) -> None:
    v = version(
        part("cmp_a", peg("prt_a")),
        part("cmp_b", peg("prt_b", port_type="mechanical.hole")),
        Connection(id="con_ab", name="ab", port_a="prt_a", port_b="prt_b", connection_type="fit"),
        Process(id="prc_a", name="make a", kind="make"),
        Function(id="fn_x", name="x"),
        edges=(Edge(id="edg_1", type="realises", source="cmp_a", target="fn_x"),),
    )

    assert validate(v, small_registry) == []
    assert validate(empty_version("p"), small_registry) == []


def test_duplicate_ids_are_reported_for_nodes_and_ports(small_registry: PackRegistry) -> None:
    v = version(part("cmp_a", peg("prt_x")), part("cmp_a"), part("cmp_b", peg("prt_x")))

    findings = [f for f in validate(v, small_registry) if f.code == "id.duplicate"]

    assert {f.node_ids[0] for f in findings} == {"cmp_a", "prt_x"}


def test_edge_findings(small_registry: PackRegistry) -> None:
    v = version(
        part("cmp_a"),
        Function(id="fn_x", name="x"),
        Requirement(id="req_r", name="r", text="r"),
        edges=(
            Edge(id="edg_dangling", type="depends_on", source="cmp_a", target="cmp_gone"),
            Edge(id="edg_loop", type="depends_on", source="cmp_a", target="cmp_a"),
            Edge(id="edg_wrong", type="realises", source="fn_x", target="cmp_a"),
            Edge(id="edg_wrong2", type="verifies", source="cmp_a", target="req_r"),
        ),
    )

    findings = validate(v, small_registry)

    assert codes(findings) == [
        "edge.dangling",
        "edge.self_loop",
        "edge.type_not_allowed",
        "edge.type_not_allowed",
    ]
    assert findings[0].node_ids == ["edg_dangling", "cmp_gone"]
    assert findings[2].node_ids == ["edg_wrong", "fn_x", "cmp_a"]


def test_unregistered_kinds_and_port_types(small_registry: PackRegistry) -> None:
    v = version(
        Component(id="cmp_a", name="a", kind="gadget"),
        Process(id="prc_a", name="a", kind="carve"),
        part("cmp_b", peg("prt_b", port_type="mechanical.mystery")),
    )

    assert codes(validate(v, small_registry)) == [
        "component.unregistered_kind",
        "process.unregistered_kind",
        "port.unregistered_type",
    ]


def test_parameter_and_property_values_are_checked_against_specs(
    small_registry: PackRegistry,
) -> None:
    wrong_domain = Port(id="prt_d", name="d", port_type="data.link", domain="mechanical")
    v = version(
        Component(id="cmp_missing", name="m", kind="part"),
        part("cmp_type", size="big"),
        part("cmp_dim", peg("prt_dim", diameter=3), size=Quantity(value=3, unit="V")),
        part("cmp_ports", peg("prt_v", diameter=3).model_copy(update={"properties": {}})),
        part("cmp_dom", wrong_domain),
        Component(
            id="cmp_extra",
            name="e",
            kind="part",
            parameters={
                "size": Parameter(name="size", value=mm(1)),
                "colour": Parameter(name="colour", value="red"),
            },
        ),
    )

    findings = validate(v, small_registry)

    assert [(f.code, f.node_ids) for f in findings] == [
        ("component.missing_value", ["cmp_missing"]),
        ("component.value_type", ["cmp_type"]),
        ("component.value_dimension", ["cmp_dim"]),
        ("port.missing_value", ["cmp_ports"]),
        ("port.domain_mismatch", ["cmp_dom"]),
        ("component.unknown_value", ["cmp_extra"]),
    ]
    assert findings[-1].severity == "warning"


def test_connection_findings(small_registry: PackRegistry) -> None:
    link = Port(id="prt_link", name="link", port_type="data.link", domain="data")
    v = version(
        part("cmp_a", peg("prt_a", diameter=3), link),
        part("cmp_b", peg("prt_b", diameter=4, port_type="mechanical.hole")),
        Connection(id="con_gone", name="g", port_a="prt_a", port_b="prt_gone", connection_type="x"),
        Connection(id="con_self", name="s", port_a="prt_a", port_b="prt_a", connection_type="x"),
        Connection(id="con_dom", name="d", port_a="prt_link", port_b="prt_b", connection_type="x"),
        Connection(id="con_rule", name="r", port_a="prt_a", port_b="prt_b", connection_type="x"),
    )

    findings = validate(v, small_registry)

    assert codes(findings) == [
        "connection.unknown_port",
        "connection.self_loop",
        "connection.domain_mismatch",
        "test.mismatch",
    ]
    # Findings from pack rules are tagged with the connection and both components.
    assert findings[-1].node_ids == ["con_rule", "cmp_a", "cmp_b"]


def test_empty_registry_rejects_every_kind(r1: ProjectVersion) -> None:
    findings = validate(r1, PackRegistry())

    assert {f.code for f in findings} == {
        "component.unregistered_kind",
        "port.unregistered_type",
        "process.unregistered_kind",
    }


@pytest.mark.parametrize("name", ["r1", "r3"])
def test_reference_products_round_trip_through_json(
    name: str, request: pytest.FixtureRequest
) -> None:
    product: ProjectVersion = request.getfixturevalue(name)

    loaded = ProjectVersion.model_validate_json(product.model_dump_json())

    assert loaded == product
    assert loaded.model_dump_json() == product.model_dump_json()


def test_json_schema_generation() -> None:
    schema = ProjectVersion.model_json_schema()

    assert schema["title"] == "ProjectVersion"
    assert {"Component", "Port", "Quantity", "Edge", "Requirement"} <= set(schema["$defs"])


def test_version_lookup_helpers(r3: ProjectVersion) -> None:
    servo = r3.node("cmp_servo_pan")

    assert isinstance(servo, Component)
    assert r3.node("cmp_nothing") is None
    assert r3.port_owners()["prt_servo_pan_signal"] is servo
    assert len(list(r3.connections())) == 13
