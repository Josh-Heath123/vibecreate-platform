import pytest
from pydantic import BaseModel, ValidationError

from vibecreate.core.model.units import (
    DIMENSIONS,
    Angle,
    AngularVelocity,
    Current,
    Force,
    Frequency,
    Length,
    Mass,
    Power,
    Quantity,
    Temperature,
    Time,
    Torque,
    Voltage,
    check_dimension,
    ureg,
)


class Holder(BaseModel):
    length: Length | None = None
    angle: Angle | None = None
    mass: Mass | None = None
    force: Force | None = None
    torque: Torque | None = None
    voltage: Voltage | None = None
    current: Current | None = None
    power: Power | None = None
    time: Time | None = None
    frequency: Frequency | None = None
    temperature: Temperature | None = None
    angular_velocity: AngularVelocity | None = None


def test_quantity_serialises_as_value_and_unit() -> None:
    quantity = Quantity(value=3, unit="mm")

    assert quantity.model_dump(mode="json") == {"value": 3.0, "unit": "millimeter"}
    assert Quantity.model_validate_json(quantity.model_dump_json()) == quantity


def test_quantity_accepts_pint_quantity_and_converts_back() -> None:
    quantity = Quantity.model_validate(ureg.Quantity(5, "V"))

    assert quantity == Quantity(value=5, unit="volt")
    assert quantity.to_pint() == ureg.Quantity(5000, "mV")
    assert str(quantity) == "5 V"


def test_quantity_rejects_unknown_unit() -> None:
    with pytest.raises(ValidationError, match="unknown unit"):
        Quantity(value=1, unit="furlongs_per_banana")


def test_quantity_is_immutable() -> None:
    quantity = Quantity(value=1, unit="mm")

    with pytest.raises(ValidationError):
        quantity.__setattr__("value", 2)


GOOD_AND_BAD = {
    "length": ("mm", "V"),
    "angle": ("degree", "percent"),
    "mass": ("g", "N"),
    "force": ("N", "kg"),
    "torque": ("N*m", "N"),
    "voltage": ("mV", "A"),
    "current": ("mA", "V"),
    "power": ("W", "J"),
    "time": ("ms", "Hz"),
    "frequency": ("kHz", "rpm"),
    "temperature": ("degC", "J"),
    "angular_velocity": ("rpm", "Hz"),
}


def test_every_dimension_has_a_case() -> None:
    assert set(GOOD_AND_BAD) == set(DIMENSIONS)


@pytest.mark.parametrize(("field", "units"), GOOD_AND_BAD.items())
def test_alias_accepts_right_dimension_and_rejects_wrong(
    field: str, units: tuple[str, str]
) -> None:
    good, bad = units

    holder = Holder.model_validate({field: {"value": 1, "unit": good}})
    assert getattr(holder, field) == Quantity(value=1, unit=good)
    with pytest.raises(ValidationError, match=f"expected a {field} quantity"):
        Holder.model_validate({field: {"value": 1, "unit": bad}})


def test_check_dimension_separates_angles_from_ratios() -> None:
    assert check_dimension(Quantity(value=90, unit="degree"), "angle")
    assert check_dimension(Quantity(value=1, unit="radian"), "angle")
    assert not check_dimension(Quantity(value=50, unit="percent"), "angle")
    assert check_dimension(Quantity(value=60, unit="deg/s"), "angular_velocity")
    assert not check_dimension(Quantity(value=60, unit="deg/s"), "frequency")
