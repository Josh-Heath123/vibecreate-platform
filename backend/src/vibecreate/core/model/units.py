"""Physical quantities with units, backed by one shared pint ``UnitRegistry``.

A :class:`Quantity` is stored as a value plus a pint unit string and serialises to JSON as
``{"value": <float>, "unit": "<pint unit string>"}``. The dimension-checked aliases
(:data:`Length`, :data:`Voltage`, ...) reject values whose unit has the wrong dimension.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any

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


@dataclass(frozen=True)
class Dimension:
    """A named physical dimension that a quantity can be checked against.

    pint treats angles as dimensionless, so ``angular`` additionally requires the unit to
    reduce to radians (for example ``degree`` or ``rpm``), which separates angles from plain
    ratios and angular velocity from frequency.
    """

    name: str
    dimensionality: str
    angular: bool = False

    def accepts(self, quantity: Quantity) -> bool:
        """Return True if ``quantity`` has this dimension."""
        unit = ureg.Unit(quantity.unit)
        if unit.dimensionality != ureg.get_dimensionality(self.dimensionality):
            return False
        _, root = ureg.get_root_units(unit)
        # pint has no public accessor for a unit's components; ``_units`` maps names to powers.
        radian_power = root._units.get("radian", 0)
        return radian_power == (1 if self.angular else 0)


DIMENSIONS: dict[str, Dimension] = {
    dim.name: dim
    for dim in (
        Dimension("length", "[length]"),
        Dimension("angle", "[]", angular=True),
        Dimension("mass", "[mass]"),
        Dimension("force", "[force]"),
        Dimension("torque", "[force] * [length]"),
        Dimension("voltage", "[electric_potential]"),
        Dimension("current", "[current]"),
        Dimension("power", "[power]"),
        Dimension("time", "[time]"),
        Dimension("frequency", "1 / [time]"),
        Dimension("temperature", "[temperature]"),
        Dimension("angular_velocity", "1 / [time]", angular=True),
    )
}
"""Every dimension the model can check, by name. Packs refer to dimensions by these names."""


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
Angle = Annotated[Quantity, _require("angle")]
Mass = Annotated[Quantity, _require("mass")]
Force = Annotated[Quantity, _require("force")]
Torque = Annotated[Quantity, _require("torque")]
Voltage = Annotated[Quantity, _require("voltage")]
Current = Annotated[Quantity, _require("current")]
Power = Annotated[Quantity, _require("power")]
Time = Annotated[Quantity, _require("time")]
Frequency = Annotated[Quantity, _require("frequency")]
Temperature = Annotated[Quantity, _require("temperature")]
AngularVelocity = Annotated[Quantity, _require("angular_velocity")]
