import pytest

from fixtures.builders import members
from vibecreate.core.model.edges import Edge
from vibecreate.core.model.nodes import (
    Comparison,
    Component,
    Connection,
    Function,
    Net,
    Node,
    Parameter,
    Parameters,
    ParameterValue,
    Port,
    Process,
    RangeTarget,
    Requirement,
    Subject,
    ValueTarget,
)
from vibecreate.core.model.project import ProjectVersion, empty_version, validate
from vibecreate.core.model.units import Quantity
from vibecreate.core.packs.registry import ConnectionContext, PackRegistry, PropertySpec
from vibecreate.core.validation.findings import Finding, error

LENGTH = PropertySpec(kind="quantity", dimension="length")


def mm(value: float) -> Quantity:
    return Quantity(value=value, unit="mm")


def diameter_rule(ctx: ConnectionContext) -> list[Finding]:
    assert ctx.port_a.port_type == "mechanical.peg"  # the registered order, not the connection's
    da, db = ctx.port_a.properties.get("diameter"), ctx.port_b.properties.get("diameter")
    if da and db and da.value != db.value:
        return [error("test.mismatch", "diameters differ")]
    return []


@pytest.fixture
def small_registry() -> PackRegistry:
    registry = PackRegistry(strict=True)
    pack = registry.for_pack("small")
    pack.component_kind("part", {"size": LENGTH})
    pack.process_kind("make")
    pack.port_type("mechanical.peg", "mechanical", {"diameter": LENGTH}, max_connections=1)
    pack.port_type("mechanical.hole", "mechanical", {"diameter": LENGTH})
    pack.port_type("data.link", "data")
    pack.connection_type("fit", ["mechanical"])
    pack.connection_type("any", ["mechanical", "data"])
    pack.compatibility_rule("mechanical.peg", "mechanical.hole", diameter_rule)
    return registry


def peg(port_id: str, diameter: float = 3, port_type: str = "mechanical.peg") -> Port:
    return Port(
        id=port_id,
        name=port_id,
        port_type=port_type,
        properties=Parameters({"diameter": Parameter(value=mm(diameter))}),
    )


def part(node_id: str, *ports: Port, size: ParameterValue | None = None) -> Component:
    parameters = Parameters({"size": Parameter(value=size if size is not None else mm(10))})
    return Component(id=node_id, name=node_id, kind="part", parameters=parameters, ports=ports)


def version(*nodes: Node, edges: tuple[Edge, ...] = ()) -> ProjectVersion:
    return ProjectVersion(project_id="p", nodes=nodes, edges=edges)


def codes(findings: list[Finding]) -> list[str]:
    return [f.code for f in findings]


def test_valid_version_has_no_findings(small_registry: PackRegistry) -> None:
    v = version(
        part("cmp_a", peg("prt_a")),
        part("cmp_b", peg("prt_b", port_type="mechanical.hole")),
        Connection(id="con_ab", name="ab", port_a="prt_b", port_b="prt_a", connection_type="fit"),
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
    assert findings[0].node_ids == ("edg_dangling", "cmp_gone")
    assert findings[2].node_ids == ("edg_wrong", "fn_x", "cmp_a")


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
    v = version(
        Component(id="cmp_missing", name="m", kind="part"),
        part("cmp_type", size="big"),
        part("cmp_dim", peg("prt_dim", diameter=3), size=Quantity(value=3, unit="V")),
        part("cmp_ports", peg("prt_v", diameter=3).model_copy(update={"properties": Parameters()})),
        Component(
            id="cmp_extra",
            name="e",
            kind="part",
            parameters=Parameters(
                {"size": Parameter(value=mm(1)), "colour": Parameter(value="red")}
            ),
        ),
    )

    findings = validate(v, small_registry)

    assert [(f.code, f.node_ids, f.port_ids) for f in findings] == [
        ("component.missing_value", ("cmp_missing",), ()),
        ("component.value_type", ("cmp_type",), ()),
        ("component.value_dimension", ("cmp_dim",), ()),
        ("port.missing_value", ("cmp_ports",), ("prt_v",)),
        ("component.unknown_value", ("cmp_extra",), ()),
    ]
    assert findings[-1].severity == "warning"


def test_connection_findings(small_registry: PackRegistry) -> None:
    link = Port(id="prt_link", name="link", port_type="data.link")
    link_2 = Port(id="prt_link_2", name="link", port_type="data.link")
    v = version(
        part("cmp_a", peg("prt_a", diameter=3), link),
        part("cmp_b", peg("prt_b", diameter=4, port_type="mechanical.hole"), link_2),
        Connection(
            id="con_gone", name="g", port_a="prt_a", port_b="prt_gone", connection_type="fit"
        ),
        Connection(id="con_self", name="s", port_a="prt_a", port_b="prt_a", connection_type="fit"),
        Connection(
            id="con_type", name="t", port_a="prt_link", port_b="prt_link_2", connection_type="x"
        ),
        Connection(
            id="con_dom", name="d", port_a="prt_link", port_b="prt_b", connection_type="any"
        ),
        Connection(
            id="con_fit", name="f", port_a="prt_link", port_b="prt_link_2", connection_type="fit"
        ),
        Connection(id="con_rule", name="r", port_a="prt_b", port_b="prt_a", connection_type="fit"),
    )

    findings = validate(v, small_registry)

    assert codes(findings) == [
        "connection.unknown_port",
        "connection.self_loop",
        "connection.unregistered_type",
        "connection.domain_mismatch",
        "connection.domain_not_allowed",
        "test.mismatch",
    ]
    # Findings from pack rules are tagged with the connection, both components and ports.
    assert findings[-1].node_ids == ("con_rule", "cmp_b", "cmp_a")
    assert findings[-1].port_ids == ("prt_b", "prt_a")


def test_max_connections_counts_connections(small_registry: PackRegistry) -> None:
    v = version(
        part("cmp_a", peg("prt_a")),
        part("cmp_b", peg("prt_b", port_type="mechanical.hole")),
        part("cmp_c", peg("prt_c", port_type="mechanical.hole")),
        Connection(id="con_ab", name="ab", port_a="prt_a", port_b="prt_b", connection_type="fit"),
        Connection(id="con_ac", name="ac", port_a="prt_a", port_b="prt_c", connection_type="fit"),
    )

    findings = validate(v, small_registry)

    assert [(f.code, f.node_ids, f.port_ids) for f in findings] == [
        ("port.max_connections", ("cmp_a", "con_ab", "con_ac"), ("prt_a",))
    ]


def requirement(
    subject: Subject | None, target: ValueTarget | RangeTarget | None = None
) -> Requirement:
    return Requirement(id="req_r", name="r", text="r", subject=subject, target=target)


def at_least(value: float, unit: str, comparison: Comparison = "ge") -> ValueTarget:
    return ValueTarget(value=Quantity(value=value, unit=unit), comparison=comparison)


@pytest.mark.parametrize(
    ("target", "codes_"),
    [
        (at_least(10, "mm"), []),
        (at_least(0.01, "m", "eq"), []),
        (at_least(1, "cm", "le"), []),
        (at_least(1, "cm", "lt"), ["requirement.unmet"]),
        (at_least(11, "mm"), ["requirement.unmet"]),
        (at_least(9.99, "mm", "gt"), []),
        (at_least(1, "V"), ["requirement.dimension_mismatch"]),
        (at_least(1, "degree"), ["requirement.dimension_mismatch"]),
        (RangeTarget(min=Quantity(value=5, unit="mm"), max=Quantity(value=2, unit="cm")), []),
        (RangeTarget(max=Quantity(value=5, unit="mm")), ["requirement.unmet"]),
        (RangeTarget(min=Quantity(value=1, unit="s")), ["requirement.dimension_mismatch"]),
        (None, []),
    ],
)
def test_requirement_evaluation(
    small_registry: PackRegistry, target: ValueTarget | RangeTarget | None, codes_: list[str]
) -> None:
    v = version(
        part("cmp_a", peg("prt_a")), requirement(Subject(node_id="cmp_a", parameter="size"), target)
    )

    findings = validate(v, small_registry)

    assert codes(findings) == codes_
    assert all(f.node_ids == ("req_r", "cmp_a") for f in findings)
    assert [f.severity for f in findings if f.code == "requirement.unmet"] in ([], ["warning"])


def test_requirement_subject_findings(small_registry: PackRegistry) -> None:
    target = at_least(1, "mm")
    a = part("cmp_a", peg("prt_a"), size="big")

    def findings_for(subject: Subject) -> list[tuple[str, str, tuple[str, ...]]]:
        found = validate(version(a, requirement(subject, target)), small_registry)
        return [(f.severity, f.code, f.port_ids) for f in found if f.code.startswith("req")]

    assert findings_for(Subject(node_id="cmp_gone", parameter="size")) == [
        ("error", "requirement.subject_missing", ())
    ]
    assert findings_for(Subject(node_id="cmp_a", port_id="prt_gone", property="diameter")) == [
        ("error", "requirement.subject_missing", ("prt_gone",))
    ]
    assert findings_for(Subject(node_id="cmp_a", parameter="mass")) == [
        ("info", "requirement.unevaluable", ())
    ]
    assert findings_for(Subject(node_id="cmp_a", port_id="prt_a", property="depth")) == [
        ("info", "requirement.unevaluable", ("prt_a",))
    ]
    assert findings_for(Subject(node_id="cmp_a", port_id="prt_a", property="diameter")) == []
    # A string parameter cannot be compared with a quantity (cmp_a's size is "big").
    assert findings_for(Subject(node_id="cmp_a", parameter="size")) == [
        ("error", "requirement.not_a_quantity", ())
    ]


def test_empty_registry_rejects_every_kind(r1: ProjectVersion) -> None:
    findings = validate(r1, PackRegistry())

    assert {f.code for f in findings} == {
        "component.unregistered_kind",
        "port.unregistered_type",
        "process.unregistered_kind",
        "connection.unregistered_type",
    }


@pytest.mark.parametrize("name", ["r1", "r2", "r3"])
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
    assert {"Component", "Port", "Quantity", "Edge", "Requirement", "Net"} <= set(schema["$defs"])
    # Read-only mappings and tuples are still plain JSON objects and arrays.
    component = schema["$defs"]["Component"]["properties"]
    assert component["parameters"]["type"] == "object"
    assert component["ports"]["type"] == "array"
    assert schema["properties"]["nodes"]["type"] == "array"


def test_version_lookup_helpers(r3: ProjectVersion) -> None:
    servo = r3.node("cmp_servo_pan")

    assert isinstance(servo, Component)
    assert r3.node("cmp_nothing") is None
    assert r3.port_owners()["prt_servo_pan_signal"] is servo
    assert len(list(r3.connections())) == 13


def test_coupled_links_warn_about_ports_without_the_coupled_property(
    small_registry: PackRegistry,
) -> None:
    pack = small_registry.for_pack("coupled")
    pack.connection_type("press", ["mechanical"], "coupled", ["diameter", "depth"])
    pack.net_type("ring", ["data.link"], "coupled", ["rate"])
    v = version(
        part("cmp_a", peg("prt_a"), Port(id="prt_l1", name="l", port_type="data.link")),
        part(
            "cmp_b",
            peg("prt_b", port_type="mechanical.hole"),
            Port(id="prt_l2", name="l", port_type="data.link"),
        ),
        Connection(id="con_ab", name="ab", port_a="prt_a", port_b="prt_b", connection_type="press"),
        Net(id="net_r", name="r", net_type="ring", members=members("prt_l1", "prt_l2")),
    )

    findings = validate(v, small_registry)

    assert [(f.severity, f.code, f.node_ids, f.port_ids) for f in findings] == [
        ("warning", "connection.coupled_property_missing", ("con_ab", "cmp_a"), ("prt_a",)),
        ("warning", "connection.coupled_property_missing", ("con_ab", "cmp_b"), ("prt_b",)),
        ("warning", "connection.coupled_property_missing", ("net_r", "cmp_a"), ("prt_l1",)),
        ("warning", "connection.coupled_property_missing", ("net_r", "cmp_b"), ("prt_l2",)),
    ]
    assert "coupled on 'depth', but port prt_a of cmp_a has no 'depth'" in findings[0].message


def test_process_parameters_are_checked_like_component_parameters(
    small_registry: PackRegistry,
) -> None:
    small_registry.for_pack("bakery").process_kind(
        "bake", {"temperature": PropertySpec(kind="quantity", dimension="temperature")}
    )

    def bake(**values: ParameterValue) -> Process:
        parameters = Parameters({k: Parameter(value=v) for k, v in values.items()})
        return Process(id="prc_b", name="b", kind="bake", parameters=parameters)

    hot = Quantity(value=180, unit="degC")
    assert validate(version(bake(temperature=hot)), small_registry) == []
    assert [
        (f.severity, f.code, f.node_ids) for f in validate(version(bake()), small_registry)
    ] == [("error", "process.missing_value", ("prc_b",))]
    assert codes(validate(version(bake(temperature=mm(3))), small_registry)) == [
        "process.value_dimension"
    ]
    assert codes(validate(version(bake(temperature="hot")), small_registry)) == [
        "process.value_type"
    ]
    assert codes(validate(version(bake(temperature=hot, colour="gold")), small_registry)) == [
        "process.unknown_value"
    ]
