from collections.abc import Callable
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from fixtures.builders import members
from vibecreate.core.model.frozen import FrozenDict
from vibecreate.core.model.nodes import (
    NODE_CLASSES,
    Artefact,
    Component,
    Net,
    Node,
    Parameter,
    ParameterValue,
    Port,
    Process,
    RangeTarget,
    Requirement,
    Subject,
    ValueTarget,
)
from vibecreate.core.model.nodes import Test as TestNode
from vibecreate.core.model.project import ProjectVersion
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
        Port(id="cmp_a", name="p", port_type="x.y")
    with pytest.raises(ValidationError, match="not a valid net ID"):
        Net(id="con_a", name="n", net_type="bus", members=members("prt_a", "prt_b"))


def test_v0_2_removed_fields_are_gone() -> None:
    assert "name" not in Parameter.model_fields
    assert "domain" not in Port.model_fields
    assert "inputs" not in Artefact.model_fields
    kinds = {name for name, cls in NODE_CLASSES.items() if "kind" in cls.model_fields}
    assert kinds == {"component", "process"}
    assert all(
        {"created_in", "updated_in"} <= set(cls.model_fields) for cls in NODE_CLASSES.values()
    )


def test_net_needs_at_least_two_members() -> None:
    with pytest.raises(ValidationError, match="at least 2"):
        Net(id="net_a", name="n", net_type="bus", members=members("prt_a"))


def test_requirement_subject_and_target_forms() -> None:
    by_parameter = Subject(node_id="cmp_a", parameter="size")
    by_port = Subject(node_id="cmp_a", port_id="prt_a", property="thread")

    assert str(by_parameter) == "cmp_a.size"
    assert str(by_port) == "cmp_a.prt_a.thread"
    for bad in (
        {"node_id": "cmp_a"},
        {"node_id": "cmp_a", "parameter": "x", "port_id": "prt_a", "property": "y"},
        {"node_id": "cmp_a", "port_id": "prt_a"},
        {"node_id": "cmp_a", "parameter": "x", "property": "y"},
    ):
        with pytest.raises(ValidationError, match="either parameter"):
            Subject.model_validate(bad)
    assert str(ValueTarget(value=mm(2), comparison="ge")) == ">= 2 mm"
    assert str(RangeTarget(min=mm(1), max=mm(2))) == "1 mm .. 2 mm"
    assert str(RangeTarget(max=mm(2))) == ".. 2 mm"
    with pytest.raises(ValidationError, match="needs min, max or both"):
        RangeTarget()
    with pytest.raises(ValidationError, match="same dimension"):
        RangeTarget(min=mm(1), max=Quantity(value=2, unit="V"))
    with pytest.raises(ValidationError, match="not be greater"):
        RangeTarget(min=mm(3), max=mm(2))
    with pytest.raises(ValidationError):
        ValueTarget.model_validate({"value": {"value": 1, "unit": "mm"}, "comparison": ">="})
    requirement = Requirement(
        id="req_a", name="A", text="t", subject=by_port, target=RangeTarget(max=mm(2))
    )
    loaded = NODE.validate_json(NODE.dump_json(requirement))
    assert loaded == requirement
    assert isinstance(loaded, Requirement) and isinstance(loaded.target, RangeTarget)
    assert Requirement(id="req_b", name="B", text="t").target is None


@pytest.mark.parametrize("value", [mm(2.5), True, 3, 0.5, "PLA"])
def test_parameter_values_round_trip_with_their_type(value: ParameterValue) -> None:
    component = Component(
        id="cmp_a",
        name="A",
        kind="k",
        parameters={"p": Parameter(value=value, derived=True, expression="x * 2")},
    )

    loaded = NODE.validate_json(NODE.dump_json(component))

    assert loaded == component
    assert type(loaded.parameters["p"].value) is type(value)


def test_node_union_loads_the_right_class_from_json() -> None:
    artefact = Artefact(id="art_model", name="Model", path="a.step", media_type="model/step")
    process = Process(id="prc_x", name="x", kind="k", created_in=1, updated_in=2)

    loaded = NODE.validate_python(artefact.model_dump())

    assert isinstance(loaded, Artefact)
    assert loaded == artefact
    assert NODE.validate_json(NODE.dump_json(process)) == process


def test_every_node_class_declares_its_type() -> None:
    for type_, cls in NODE_CLASSES.items():
        assert cls.model_fields["type"].default == type_


def test_component_finds_its_ports() -> None:
    port = Port(id="prt_a", name="a", port_type="x.y")
    component = Component(id="cmp_a", name="A", kind="k", ports=(port,))

    assert component.port("prt_a") is port
    assert component.port("prt_b") is None


def test_test_node_is_not_collected_by_pytest() -> None:
    assert TestNode.__test__ is False


def test_nested_mappings_and_sequences_are_immutable(r2: ProjectVersion) -> None:
    loaded = ProjectVersion.model_validate_json(r2.model_dump_json())
    mcu = loaded.node("cmp_mcu")
    firmware = loaded.node("cmp_firmware")
    bus = loaded.node("net_i2c")
    assert isinstance(mcu, Component) and isinstance(bus, Net) and firmware is not None
    port = mcu.ports[0]

    assert isinstance(firmware.parameters, FrozenDict)
    # Typed as Any: the type checker would (rightly) reject these mutations statically.
    parameters: Any = firmware.parameters
    properties: Any = port.properties
    ports: Any = mcu.ports
    net_members: Any = bus.members
    nodes: Any = loaded.nodes
    edges: Any = loaded.edges
    attempts: list[Callable[[], object]] = [
        lambda: parameters.__setitem__("x", Parameter(value=1)),
        lambda: parameters.__delitem__("log_interval"),
        lambda: parameters.update({}),
        lambda: parameters.pop("log_interval"),
        lambda: parameters.clear(),
        lambda: properties.__setitem__("x", Parameter(value=1)),
        lambda: ports.__setitem__(0, port),
        lambda: ports.append(port),
        lambda: net_members.__setitem__(0, "prt_x"),
        lambda: nodes.__setitem__(0, mcu),
        lambda: edges.__delitem__(0),
        lambda: setattr(parameters, "_data", {}),
        lambda: setattr(mcu, "ports", ()),
    ]
    for attempt in attempts:
        with pytest.raises((TypeError, AttributeError, ValidationError)):
            attempt()
    assert loaded == r2


def test_frozen_dict_behaves_as_a_hashable_mapping() -> None:
    first = FrozenDict({"a": 1, "b": 2})

    assert first == {"a": 1, "b": 2} == FrozenDict({"b": 2, "a": 1})
    assert hash(first) == hash(FrozenDict({"b": 2, "a": 1}))
    assert dict(first) == {"a": 1, "b": 2} and len(first) == 2 and "a" in first
    assert repr(first) == "FrozenDict({'a': 1, 'b': 2})"
    assert first != [("a", 1)]
    component = Component(id="cmp_a", name="A", kind="k", parameters={"p": Parameter(value=1)})
    assert isinstance(component.parameters, FrozenDict)
    assert hash(component) == hash(component.model_copy())
    assert component.model_copy(deep=True) == component
