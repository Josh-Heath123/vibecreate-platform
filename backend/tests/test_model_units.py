import pytest
from pydantic import BaseModel, ValidationError

from vibecreate.core.model.units import (
    DIMENSIONS,
    Acceleration,
    Angle,
    AngularVelocity,
    Area,
    Capacitance,
    Charge,
    Current,
    DataRate,
    Density,
    Energy,
    Force,
    Frequency,
    Information,
    Length,
    LinearVelocity,
    Mass,
    Power,
    Pressure,
    Quantity,
    Resistance,
    Temperature,
    TemperatureDelta,
    Time,
    Torque,
    Voltage,
    Volume,
    check_dimension,
    same_dimension,
    tagged_powers,
    ureg,
)


class Holder(BaseModel):
    length: Length | None = None
    area: Area | None = None
    volume: Volume | None = None
    angle: Angle | None = None
    mass: Mass | None = None
    density: Density | None = None
    force: Force | None = None
    torque: Torque | None = None
    pressure: Pressure | None = None
    energy: Energy | None = None
    power: Power | None = None
    voltage: Voltage | None = None
    current: Current | None = None
    charge: Charge | None = None
    resistance: Resistance | None = None
    capacitance: Capacitance | None = None
    time: Time | None = None
    frequency: Frequency | None = None
    angular_velocity: AngularVelocity | None = None
    linear_velocity: LinearVelocity | None = None
    acceleration: Acceleration | None = None
    temperature: Temperature | None = None
    temperature_delta: TemperatureDelta | None = None
    information: Information | None = None
    data_rate: DataRate | None = None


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
    "area": ("mm**2", "mm"),
    "volume": ("ml", "mm**2"),
    "angle": ("degree", "percent"),
    "mass": ("g", "N"),
    "density": ("g/cm**3", "g"),
    "force": ("N", "kg"),
    "torque": ("N*m", "N"),
    "pressure": ("kPa", "N"),
    "energy": ("Wh", "W"),
    "power": ("W", "J"),
    "voltage": ("mV", "A"),
    "current": ("mA", "V"),
    "charge": ("mAh", "mA"),
    "resistance": ("kohm", "V"),
    "capacitance": ("uF", "H"),
    "time": ("ms", "Hz"),
    "frequency": ("kHz", "rpm"),
    "angular_velocity": ("rpm", "Hz"),
    "linear_velocity": ("mm/s", "mm"),
    "acceleration": ("m/s**2", "m/s"),
    "temperature": ("degC", "delta_degC"),
    "temperature_delta": ("delta_degC", "degC"),
    "information": ("MB", "percent"),
    "data_rate": ("Mbit/s", "kHz"),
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


def test_pint_still_treats_angles_and_information_as_dimensionless() -> None:
    """If this fails after a pint upgrade, revisit ``tagged_powers`` and ``Dimension``."""
    for name in ("radian", "degree", "bit", "byte"):
        assert ureg.Unit(name).dimensionality == ureg.Unit("percent").dimensionality, name
    assert ureg.Unit("rpm").dimensionality == ureg.Unit("Hz").dimensionality
    assert tagged_powers(ureg.Unit("degree")) == {"radian": 1, "bit": 0}
    assert tagged_powers(ureg.Unit("rpm")) == {"radian": 1, "bit": 0}
    assert tagged_powers(ureg.Unit("MB/s")) == {"radian": 0, "bit": 1}
    assert tagged_powers(ureg.Unit("percent")) == {"radian": 0, "bit": 0}
    assert tagged_powers(ureg.Unit("Hz")) == {"radian": 0, "bit": 0}


def test_known_limitation_torque_accepts_joules() -> None:
    """pint gives torque and energy the same dimension; v0.2 accepts this (documented)."""
    assert check_dimension(Quantity(value=1, unit="J"), "torque")
    assert check_dimension(Quantity(value=1, unit="N*m"), "energy")


def test_temperature_delta_rejects_offset_units() -> None:
    assert not check_dimension(Quantity(value=5, unit="degC"), "temperature_delta")
    assert not check_dimension(Quantity(value=5, unit="degF"), "temperature_delta")
    assert check_dimension(Quantity(value=5, unit="delta_degC"), "temperature_delta")
    assert check_dimension(Quantity(value=5, unit="kelvin"), "temperature_delta")
    assert check_dimension(Quantity(value=300, unit="kelvin"), "temperature")
    assert not check_dimension(Quantity(value=5, unit="delta_degC"), "temperature")


def test_same_dimension_separates_tagged_units() -> None:
    def q(unit: str) -> Quantity:
        return Quantity(value=1, unit=unit)

    assert same_dimension(q("mm"), q("km"))
    assert not same_dimension(q("degree"), q("percent"))
    assert not same_dimension(q("byte"), q(""))
    assert same_dimension(q(""), q("percent"))


def test_pitch_and_lead_are_lengths_per_revolution() -> None:
    """A lead of 8 mm per revolution is entered as 8 mm; per-turn units are rejected."""
    assert check_dimension(Quantity(value=8, unit="mm"), "length")
    assert not check_dimension(Quantity(value=8, unit="mm/turn"), "length")
