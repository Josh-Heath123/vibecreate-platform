"""Range-valued parameters and requirements about ranges (ADR-0011)."""

from __future__ import annotations

import pytest

from fixtures.builders import q
from vibecreate.core.model.changes import ChangeSet, UpdateNode, describe
from vibecreate.core.model.nodes import (
    Comparison,
    Component,
    Node,
    Parameter,
    Parameters,
    ParameterValue,
    Port,
    QuantityRange,
    RangeTarget,
    Requirement,
    Subject,
    Target,
    ValueTarget,
)
from vibecreate.core.model.project import ProjectVersion, validate
from vibecreate.core.packs.registry import PackRegistry, PropertySpec
from vibecreate.core.validation.findings import Finding

TRAVEL = PropertySpec(kind="range", dimension="angle", required=False)


def deg(low: float, high: float) -> QuantityRange:
    return QuantityRange(min=q(low, "degree"), max=q(high, "degree"))


@pytest.fixture
def range_registry() -> PackRegistry:
    registry = PackRegistry(strict=True)
    pack = registry.for_pack("ranges")
    pack.component_kind("joint", {"travel": TRAVEL})
    pack.port_type("data.command", "data", {"command_range": TRAVEL})
    return registry


def joint(
    value: ParameterValue | None = None, port_value: ParameterValue | None = None
) -> Component:
    params = Parameters({"travel": Parameter(value=value)}) if value is not None else Parameters()
    properties = (
        Parameters({"command_range": Parameter(value=port_value)})
        if port_value is not None
        else Parameters()
    )
    return Component(
        id="cmp_joint",
        name="joint",
        kind="joint",
        parameters=params,
        ports=(Port(id="prt_cmd", name="cmd", port_type="data.command", properties=properties),),
    )


def version(*nodes: Node) -> ProjectVersion:
    return ProjectVersion(project_id="p", nodes=nodes)


def found(findings: list[Finding]) -> list[tuple[str, str, tuple[str, ...]]]:
    return [(f.severity, f.code, f.port_ids) for f in findings]


def test_a_range_parameter_round_trips_as_json_and_is_in_the_schema() -> None:
    parameter = Parameter(value=deg(20, 160))
    dumped = parameter.model_dump(mode="json")

    assert dumped["value"] == {
        "min": {"value": 20.0, "unit": "degree"},
        "max": {"value": 160.0, "unit": "degree"},
    }
    assert Parameter.model_validate(dumped) == parameter
    assert Parameter.model_validate({"value": {"value": 3, "unit": "mm"}}).value == q(3, "mm")
    v = version(joint(deg(0, 90), deg(20, 160)))
    assert ProjectVersion.model_validate_json(v.model_dump_json()) == v
    assert "QuantityRange" in ProjectVersion.model_json_schema()["$defs"]
    assert str(deg(20, 160)) == "20 deg..160 deg"


def test_both_bounds_are_required() -> None:
    with pytest.raises(ValueError):
        QuantityRange.model_validate({"min": {"value": 1, "unit": "mm"}})


def test_range_spec_kind_needs_a_dimension() -> None:
    with pytest.raises(ValueError, match="range spec needs a dimension"):
        PropertySpec(kind="range")


def test_valid_ranges_have_no_findings(range_registry: PackRegistry) -> None:
    assert validate(version(joint(deg(0, 90), deg(20, 160))), range_registry) == []
    assert validate(version(joint(deg(45, 45))), range_registry) == []


def test_invalid_ranges_are_reported(range_registry: PackRegistry) -> None:
    reversed_range = deg(160, 20)
    mixed = QuantityRange(min=q(0, "degree"), max=q(10, "mm"))

    findings = validate(version(joint(reversed_range, mixed)), range_registry)

    assert found(findings) == [
        ("error", "parameter.range_invalid", ()),
        ("error", "parameter.range_invalid", ("prt_cmd",)),
    ]
    assert findings[0].node_ids == ("cmp_joint",)
    assert "greater than max" in findings[0].message
    assert "different dimensions" in findings[1].message


def test_range_values_are_checked_against_the_spec(range_registry: PackRegistry) -> None:
    millimetres = QuantityRange(min=q(0, "mm"), max=q(10, "mm"))
    ratio = QuantityRange(min=q(0, "percent"), max=q(50, "percent"))

    assert found(validate(version(joint(millimetres, ratio)), range_registry)) == [
        ("error", "component.value_dimension", ()),
        ("error", "port.value_dimension", ("prt_cmd",)),  # a ratio is not an angle
    ]
    assert found(validate(version(joint(q(90, "degree"))), range_registry)) == [
        ("error", "component.value_type", ())
    ]


def requirement(target: Target) -> Requirement:
    return Requirement(
        id="req_travel",
        name="travel",
        text="the joint moves within limits",
        subject=Subject(node_id="cmp_joint", port_id="prt_cmd", property="command_range"),
        target=target,
    )


def evaluate(registry: PackRegistry, subject: QuantityRange, target: Target) -> list[str]:
    findings = validate(version(joint(port_value=subject), requirement(target)), registry)
    return [f.code for f in findings]


@pytest.mark.parametrize(
    ("target", "met"),
    [
        (RangeTarget(min=q(0, "degree"), max=q(180, "degree")), True),
        (RangeTarget(min=q(20, "degree"), max=q(160, "degree")), True),  # bounds inclusive
        (RangeTarget(min=q(30, "degree"), max=q(180, "degree")), False),
        (RangeTarget(min=q(0, "degree"), max=q(150, "degree")), False),
        (RangeTarget(max=q(3, "radian")), True),  # 171.9 degrees, through pint
        (RangeTarget(min=q(25, "degree")), False),
    ],
)
def test_a_range_target_must_contain_the_subject_range(
    range_registry: PackRegistry, target: RangeTarget, met: bool
) -> None:
    codes = evaluate(range_registry, deg(20, 160), target)

    assert codes == ([] if met else ["requirement.unmet"])


@pytest.mark.parametrize(
    ("comparison", "value", "met"),
    [
        ("le", 160, True),  # le compares the max
        ("le", 159, False),
        ("lt", 160, False),
        ("ge", 20, True),  # ge compares the min
        ("ge", 21, False),
        ("gt", 19, True),
        ("eq", 20, False),  # eq needs min == max == target
    ],
)
def test_a_comparison_target_uses_the_max_or_the_min(
    range_registry: PackRegistry, comparison: Comparison, value: float, met: bool
) -> None:
    target = ValueTarget(value=q(value, "degree"), comparison=comparison)

    codes = evaluate(range_registry, deg(20, 160), target)

    assert codes == ([] if met else ["requirement.unmet"])


def test_eq_is_met_by_a_single_point_range(range_registry: PackRegistry) -> None:
    target = ValueTarget(value=q(45, "degree"), comparison="eq")

    assert evaluate(range_registry, deg(45, 45), target) == []


def test_a_range_subject_of_another_dimension_cannot_be_compared(
    range_registry: PackRegistry,
) -> None:
    by_length = RangeTarget(min=q(0, "mm"), max=q(10, "mm"))
    by_ratio = ValueTarget(value=q(50, "percent"), comparison="le")  # an angle is not a ratio

    assert evaluate(range_registry, deg(20, 160), by_length) == ["requirement.dimension_mismatch"]
    assert evaluate(range_registry, deg(20, 160), by_ratio) == ["requirement.dimension_mismatch"]


def test_an_invalid_range_subject_is_not_evaluated(range_registry: PackRegistry) -> None:
    target = RangeTarget(min=q(0, "degree"), max=q(180, "degree"))

    assert evaluate(range_registry, deg(160, 20), target) == [
        "parameter.range_invalid",
        "requirement.unevaluable",
    ]


def test_describe_renders_ranges_as_min_dot_dot_max() -> None:
    before = version(joint(port_value=deg(20, 160)))
    change_set = ChangeSet(
        id="cs_narrow",
        author="user",
        summary="narrow",
        operations=(UpdateNode(node=joint(port_value=deg(30, 150)), reason="narrower"),),
    )

    assert describe(change_set, before).splitlines()[1] == (
        "  ~ cmp_joint.prt_cmd.command_range: 20 deg..160 deg -> 30 deg..150 deg"
    )
