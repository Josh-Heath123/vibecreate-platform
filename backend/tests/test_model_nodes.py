import pytest
from pydantic import TypeAdapter, ValidationError

from vibecreate.core.model.nodes import (
    NODE_CLASSES,
    Artefact,
    Component,
    Node,
    Parameter,
    ParameterValue,
    Port,
    Requirement,
)
from vibecreate.core.model.nodes import Test as TestNode
from vibecreate.core.model.units import Quantity

NODE = TypeAdapter[Node](Node)


def mm(value: float) -> Quantity:
    return Quantity(value=value, unit="mm")


def test_nodes_are_immutable() -> None:
    component = Component(id="cmp_a", name="A", kind="k")

    with pytest.raises(ValidationError):
        component.__setattr__("name", "B")


def test_node_id_must_carry_its_type_prefix() -> None:
    with pytest.raises(ValidationError, match="not a valid component ID"):
        Component(id="fn_a", name="A", kind="k")
    with pytest.raises(ValidationError, match="not a valid port ID"):
        Port(id="cmp_a", name="p", port_type="x.y", domain="data")


def test_parameter_key_must_match_its_name() -> None:
    with pytest.raises(ValidationError, match="does not match its name"):
        Component(
            id="cmp_a",
            name="A",
            kind="k",
            parameters={"width": Parameter(name="height", value=mm(1))},
        )


def test_requirement_target_and_comparison_go_together() -> None:
    with pytest.raises(ValidationError, match="together"):
        Requirement(id="req_a", name="A", text="t", target=mm(1))
    assert Requirement(id="req_a", name="A", text="t").target is None


@pytest.mark.parametrize("value", [mm(2.5), True, 3, 0.5, "PLA"])
def test_parameter_values_round_trip_with_their_type(value: ParameterValue) -> None:
    component = Component(
        id="cmp_a",
        name="A",
        kind="k",
        parameters={"p": Parameter(name="p", value=value, derived=True, expression="x * 2")},
    )

    loaded = NODE.validate_json(NODE.dump_json(component))

    assert loaded == component
    assert type(loaded.parameters["p"].value) is type(value)


def test_node_union_loads_the_right_class_from_json() -> None:
    artefact = Artefact(
        id="art_model", name="Model", path="a.step", media_type="model/step", inputs={"cmp_a": 3}
    )

    loaded = NODE.validate_python(artefact.model_dump())

    assert isinstance(loaded, Artefact)
    assert loaded.inputs == {"cmp_a": 3}


def test_every_node_class_declares_its_type() -> None:
    for type_, cls in NODE_CLASSES.items():
        assert cls.model_fields["type"].default == type_


def test_component_finds_its_ports() -> None:
    port = Port(id="prt_a", name="a", port_type="x.y", domain="data")
    component = Component(id="cmp_a", name="A", kind="k", ports=[port])

    assert component.port("prt_a") is port
    assert component.port("prt_b") is None


def test_test_node_is_not_collected_by_pytest() -> None:
    assert TestNode.__test__ is False
