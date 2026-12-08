"""Physical quantities with units, backed by one shared pint ``UnitRegistry``.

A :class:`Quantity` is stored as a value plus a pint unit string and serialises to JSON as
``{"value": <float>, "unit": "<pint unit string>"}``. The dimension-checked aliases
(:data:`Length`, :data:`Voltage`, ...) reject values whose unit has the wrong dimension.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any, Literal

import pint
from pydantic import AfterValidator, BaseModel, ConfigDict, field_validator, model_validator

ureg = pint.UnitRegistry()
"""The one unit registry shared by the whole application."""


class Quantity(BaseModel):
    """A value with a unit, for example 3 mm or 5 V.

    ``unit`` is any unit string pint understands; it is normalised to pint's canonical
    spelling (``"mm"`` becomes ``"millimeter"``) so that JSON round trips are stable.
    A ``pint.Quantity`` may be passed wherever a ``Quantity`` is expected.
    """

    model_config = ConfigDict(frozen=True)

    value: float
    unit: str

    @model_validator(mode="before")
    @classmethod
    def _accept_pint_quantity(cls, data: Any) -> Any:
        if isinstance(data, pint.Quantity):
            return {"value": float(data.magnitude), "unit": str(data.units)}
        return data

    @field_validator("unit")
    @classmethod
    def _normalise_unit(cls, unit: str) -> str:
        try:
            return str(ureg.Unit(unit))
        except (pint.errors.UndefinedUnitError, ValueError, AttributeError, TypeError) as exc:
            raise ValueError(f"unknown unit {unit!r}") from exc

    def to_pint(self) -> pint.Quantity:
        """Return this quantity as a ``pint.Quantity`` in the shared registry."""
        return ureg.Quantity(self.value, self.unit)

    def __str__(self) -> str:
        return f"{self.value:g} {ureg.Unit(self.unit):~}"


TAGGED_BASE_UNITS: tuple[str, ...] = ("radian", "bit")
"""Base units pint treats as dimensionless, which the model nevertheless tells apart."""


def tagged_powers(unit: pint.Unit) -> dict[str, int]:
    """Return the power of each of :data:`TAGGED_BASE_UNITS` in ``unit``'s root units.

    pint treats angles and information as dimensionless: ``degree`` and ``percent`` have
    the same dimensionality, as do ``rpm`` and ``Hz``, or ``byte`` and ``1``. This is the
    only place the model looks behind pint's dimensionality to separate them. pint has no
    public accessor for a unit's components, so this reads ``Unit._units``; a test pins
    its behaviour so a pint upgrade that changes it fails loudly.
    """
    _, root = ureg.get_root_units(unit)
    components = root._units
    return {name: int(components.get(name, 0).real) for name in TAGGED_BASE_UNITS}


def is_offset_unit(unit: pint.Unit) -> bool:
    """Return True for a unit with an offset zero point, such as ``degC`` or ``degF``."""
    return bool(ureg.Quantity(0, unit).to_base_units().magnitude != 0)


@dataclass(frozen=True)
class Dimension:
    """A named physical dimension that a quantity can be checked against.

    ``tag`` names one of :data:`TAGGED_BASE_UNITS` that the unit must contain once (all
    others must be absent), which separates angles from plain ratios, angular velocity
    from frequency and data rates from frequency. ``temperature`` restricts temperature
    units: ``"absolute"`` rejects ``delta_*`` units, ``"delta"`` rejects offset units
    such as ``degC`` (``kelvin`` is valid for both).
    """

    name: str
    dimensionality: str
    tag: str | None = None
    temperature: Literal["absolute", "delta"] | None = None

    def accepts(self, quantity: Quantity) -> bool:
        """Return True if ``quantity`` has this dimension."""
        unit = ureg.Unit(quantity.unit)
        if unit.dimensionality != ureg.get_dimensionality(self.dimensionality):
            return False
        expected = {name: int(name == self.tag) for name in TAGGED_BASE_UNITS}
        if tagged_powers(unit) != expected:
            return False
        if self.temperature == "delta":
            return not is_offset_unit(unit)
        if self.temperature == "absolute":
            return not str(unit).startswith("delta_")
        return True


DIMENSIONS: dict[str, Dimension] = {
    dim.name: dim
    for dim in (
        Dimension("length", "[length]"),
        Dimension("area", "[length] ** 2"),
        Dimension("volume", "[length] ** 3"),
        Dimension("angle", "[]", tag="radian"),
        Dimension("mass", "[mass]"),
        Dimension("density", "[mass] / [length] ** 3"),
        Dimension("force", "[force]"),
        Dimension("torque", "[force] * [length]"),
        Dimension("pressure", "[pressure]"),
        Dimension("energy", "[energy]"),
        Dimension("power", "[power]"),
        Dimension("voltage", "[electric_potential]"),
        Dimension("current", "[current]"),
        Dimension("charge", "[current] * [time]"),
        Dimension("resistance", "[resistance]"),
        Dimension("capacitance", "[capacitance]"),
        Dimension("time", "[time]"),
        Dimension("frequency", "1 / [time]"),
        Dimension("angular_velocity", "1 / [time]", tag="radian"),
        Dimension("linear_velocity", "[length] / [time]"),
        Dimension("acceleration", "[length] / [time] ** 2"),
        Dimension("temperature", "[temperature]", temperature="absolute"),
        Dimension("temperature_delta", "[temperature]", temperature="delta"),
        Dimension("information", "[]", tag="bit"),
        Dimension("data_rate", "1 / [time]", tag="bit"),
    )
}
"""Every dimension the model can check, by name. Packs refer to dimensions by these names.

Known limit: ``torque`` and ``energy`` have the same dimensionality, so a torque field
accepts joules (and an energy field accepts newton metres).
"""


def same_dimension(a: Quantity, b: Quantity) -> bool:
    """Return True if ``a`` and ``b`` can be compared: same dimensionality and tags.

    Unlike pint, this tells angles, information and plain ratios apart.
    """
    unit_a, unit_b = ureg.Unit(a.unit), ureg.Unit(b.unit)
    return unit_a.dimensionality == unit_b.dimensionality and tagged_powers(
        unit_a
    ) == tagged_powers(unit_b)


def check_dimension(quantity: Quantity, dimension: str) -> bool:
    """Return True if ``quantity`` has the named dimension (a key of :data:`DIMENSIONS`)."""
    return DIMENSIONS[dimension].accepts(quantity)


def _require(dimension: str) -> AfterValidator:
    def validate(quantity: Quantity) -> Quantity:
        if not check_dimension(quantity, dimension):
            raise ValueError(f"expected a {dimension} quantity, got unit {quantity.unit!r}")
        return quantity

    return AfterValidator(validate)


Length = Annotated[Quantity, _require("length")]
"""A length. Thread pitch, belt pitch and screw lead are also Lengths: the travel per
revolution, entered as for example ``8 mm`` (not ``8 mm/turn``, which pint gives an inverse
angle and this alias rejects)."""
Area = Annotated[Quantity, _require("area")]
Volume = Annotated[Quantity, _require("volume")]
Angle = Annotated[Quantity, _require("angle")]
Mass = Annotated[Quantity, _require("mass")]
Density = Annotated[Quantity, _require("density")]
Force = Annotated[Quantity, _require("force")]
Torque = Annotated[Quantity, _require("torque")]
Pressure = Annotated[Quantity, _require("pressure")]
Energy = Annotated[Quantity, _require("energy")]
Power = Annotated[Quantity, _require("power")]
Voltage = Annotated[Quantity, _require("voltage")]
Current = Annotated[Quantity, _require("current")]
Charge = Annotated[Quantity, _require("charge")]
Resistance = Annotated[Quantity, _require("resistance")]
Capacitance = Annotated[Quantity, _require("capacitance")]
Time = Annotated[Quantity, _require("time")]
Frequency = Annotated[Quantity, _require("frequency")]
AngularVelocity = Annotated[Quantity, _require("angular_velocity")]
LinearVelocity = Annotated[Quantity, _require("linear_velocity")]
Acceleration = Annotated[Quantity, _require("acceleration")]
Temperature = Annotated[Quantity, _require("temperature")]
TemperatureDelta = Annotated[Quantity, _require("temperature_delta")]
Information = Annotated[Quantity, _require("information")]
DataRate = Annotated[Quantity, _require("data_rate")]
