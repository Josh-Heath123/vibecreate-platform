"""Electrical component kinds, port, connection and net types, and their rules.

Moved from the test fixture pack (TASK-0005). Port, connection and net type names keep
their ``electrical.`` (domain) prefix; component kinds take the pack's ``electronics.``
prefix.

A GPIO pin (``electrical.gpio``) has no direction of its own: what it is used for comes
from what it is wired to. Wired to a PWM input it drives a PWM signal; wired to a digital
input it drives a digital output; a member of an I2C bus net with the ``sda`` or ``scl``
role is an open-drain bus line. Its capabilities (from the board file) say what it can do.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from vibecreate.core.model.nodes import Component, Port
from vibecreate.core.model.units import Quantity, ureg
from vibecreate.core.packs.registry import (
    ConnectionContext,
    NetContext,
    NetRoleSpec,
    PackRegistrar,
    PropertySpec,
)
from vibecreate.core.validation.findings import Finding, error

MCU_BOARD = "electronics.mcu_board"
POWER_SUPPLY = "electronics.power_supply"
REGULATOR = "electronics.regulator"

GPIO = "electrical.gpio"
PWM_OUTPUT = "electrical.pwm_output"
PWM_INPUT = "electrical.pwm_input"
DIGITAL_INPUT = "electrical.digital_input"
POWER_OUTPUT = "electrical.power_output"
POWER_INPUT = "electrical.power_input"
GROUND = "electrical.ground"
I2C_TARGET = "electrical.i2c_target"
SPI_CONTROLLER = "electrical.spi_controller"
SPI_TARGET = "electrical.spi_target"

WIRE = "electrical.wire"
I2C_BUS = "electrical.i2c_bus"
POWER_RAIL = "electrical.power_rail"
GROUND_NET = "electrical.ground_net"

SDA, SCL, TARGET = "sda", "scl", "target"
I2C_LINES = (SDA, SCL)
"""The roles of the GPIO members of an I2C bus net: its data and clock lines."""
I2C_ROLES: dict[str, NetRoleSpec] = {
    # One controller pin pair per bus: the bus needs exactly one SDA and one SCL GPIO.
    SDA: NetRoleSpec(
        port_types=frozenset({GPIO}), min_members=1, max_members=1, description="data line"
    ),
    SCL: NetRoleSpec(
        port_types=frozenset({GPIO}), min_members=1, max_members=1, description="clock line"
    ),
    TARGET: NetRoleSpec(port_types=frozenset({I2C_TARGET}), description="a device on the bus"),
}
"""Roles on an ``electrical.i2c_bus`` net (ADR-0009)."""


def _quantity(dimension: str, description: str = "", required: bool = True) -> PropertySpec:
    return PropertySpec(
        kind="quantity", dimension=dimension, required=required, description=description
    )


VOLTAGE = _quantity("voltage")
CURRENT = _quantity("current")
NUMBER = PropertySpec(kind="number")
STRING = PropertySpec(kind="string", required=False)
FLAG = PropertySpec(kind="boolean", required=False)


def _capability(description: str) -> PropertySpec:
    return PropertySpec(kind="boolean", description=description)


COMPONENT_KINDS: dict[str, dict[str, PropertySpec]] = {
    MCU_BOARD: {
        "board": PropertySpec(kind="string", required=False, description="board file ID"),
        "firmware_platform": PropertySpec(
            kind="string", required=False, description="PlatformIO platform"
        ),
        "firmware_board": PropertySpec(
            kind="string", required=False, description="PlatformIO board"
        ),
        "firmware_framework": PropertySpec(
            kind="string", required=False, description="firmware framework"
        ),
    },
    POWER_SUPPLY: {},
    REGULATOR: {},
}

PORT_TYPES: dict[str, dict[str, PropertySpec]] = {
    GPIO: {
        "gpio": PropertySpec(kind="number", description="GPIO number"),
        "digital_out": _capability("can drive a digital output"),
        "pwm": _capability("can drive a PWM signal"),
        "adc": _capability("has an analogue input"),
        "input_only": _capability("can only be an input"),
        "strapping": _capability("sampled at reset to choose a boot mode"),
        "logic_level": _quantity("voltage", "high logic level"),
    },
    PWM_OUTPUT: {"logic_level": VOLTAGE},
    PWM_INPUT: {
        "five_volt_only": FLAG,
        "protocol": PropertySpec(
            kind="string", required=False, description="signal convention, e.g. 'servo'"
        ),
        "command_range": PropertySpec(
            kind="range",
            dimension="angle",
            required=False,
            description="commanded range: the angles the input will be driven across",
        ),
    },
    DIGITAL_INPUT: {"five_volt_only": FLAG},
    POWER_OUTPUT: {"voltage": VOLTAGE, "max_current": CURRENT},
    POWER_INPUT: {
        "min_voltage": VOLTAGE,
        "max_voltage": VOLTAGE,
        "current_draw": _quantity("current", required=False),
    },
    GROUND: {},
    I2C_TARGET: {
        "address": NUMBER,
        "device": PropertySpec(
            kind="string", required=False, description="device type, e.g. 'sht31'"
        ),
    },
    SPI_CONTROLLER: {},
    SPI_TARGET: {},
}

MAX_CONNECTIONS: dict[str, int] = {SPI_TARGET: 1}

DRIVEN_INPUTS: dict[str, str] = {PWM_INPUT: "pwm", DIGITAL_INPUT: "digital_out"}
"""Input port types a GPIO drives when wired to them, and the capability that needs."""

FIVE_VOLT_LOGIC_MIN = ureg.Quantity(4.5, "volt")


def register_kinds(pack: PackRegistrar) -> None:
    """Register the component kinds, port, connection and net types and rules."""
    for kind, parameters in COMPONENT_KINDS.items():
        pack.component_kind(kind, parameters)
    for port_type, properties in PORT_TYPES.items():
        pack.port_type(port_type, "electrical", properties, MAX_CONNECTIONS.get(port_type))
    pack.connection_type(WIRE, ["electrical"])
    pack.net_type(I2C_BUS, [GPIO, I2C_TARGET], validator=i2c_bus, roles=I2C_ROLES)
    pack.net_type(POWER_RAIL, [POWER_OUTPUT, POWER_INPUT], validator=supply_current_budget)
    pack.net_type(GROUND_NET, [GROUND])
    pack.compatibility_rule(POWER_OUTPUT, POWER_INPUT, voltage_range)
    pack.compatibility_rule(PWM_OUTPUT, PWM_INPUT, logic_level)
    for driven in DRIVEN_INPUTS:
        pack.compatibility_rule(GPIO, driven, gpio_output)
        pack.compatibility_rule(GPIO, driven, logic_level)


def quantity(port: Port, name: str) -> Quantity | None:
    """Return a port property if it is a quantity, else None."""
    parameter = port.properties.get(name)
    return parameter.value if parameter and isinstance(parameter.value, Quantity) else None


def flag(port: Port, name: str) -> bool:
    """Return a boolean port property; a missing one is False."""
    parameter = port.properties.get(name)
    return parameter is not None and parameter.value is True


# --- Compatibility rules (port_a has the first registered port type) -------------------


def voltage_range(ctx: ConnectionContext) -> list[Finding]:
    """A power output's voltage must be inside the power input's range."""
    voltage = quantity(ctx.port_a, "voltage")
    low, high = quantity(ctx.port_b, "min_voltage"), quantity(ctx.port_b, "max_voltage")
    if voltage is None or low is None or high is None:
        return []
    if low.to_pint() <= voltage.to_pint() <= high.to_pint():
        return []
    return [
        error(
            "electronics.voltage_out_of_range",
            f"supply {voltage} is outside the input range {low} to {high}",
        )
    ]


def logic_level(ctx: ConnectionContext) -> list[Finding]:
    """An input flagged ``five_volt_only`` needs a 5 V logic-level output."""
    level = quantity(ctx.port_a, "logic_level")
    if not flag(ctx.port_b, "five_volt_only") or level is None:
        return []
    if level.to_pint() >= FIVE_VOLT_LOGIC_MIN:
        return []
    return [
        error("electronics.logic_level_too_low", f"{level} logic output drives a 5 V-only input")
    ]


def gpio_output(ctx: ConnectionContext) -> list[Finding]:
    """A GPIO that drives an input must be able to: not input-only, and capable."""
    pin, needed = ctx.port_a, DRIVEN_INPUTS[ctx.port_b.port_type]
    name = pin.name or pin.id
    if flag(pin, "input_only"):
        return [
            error(
                "electronics.output_on_input_only_pin",
                f"{name} is input-only and cannot drive {ctx.port_b.port_type}",
            )
        ]
    if not flag(pin, needed):
        return [
            error(
                "electronics.pin_lacks_capability",
                f"{name} has no {needed!r} capability for {ctx.port_b.port_type}",
            )
        ]
    return []


# --- Net validators --------------------------------------------------------------------


def i2c_bus(ctx: NetContext) -> list[Finding]:
    """The SDA and SCL members are output-capable GPIOs; target addresses are unique.

    That there is exactly one ``sda`` and one ``scl`` GPIO, and that every other member is
    a ``target``, is checked by core from :data:`I2C_ROLES` before this runs.
    """
    return [*_i2c_lines(ctx), *_unique_addresses(ctx)]


def _i2c_lines(ctx: NetContext) -> list[Finding]:
    return [
        error(
            "electronics.i2c_pin_not_capable",
            f"{member.port.name or member.port.id} cannot be I2C {line.upper()}",
            member.component.id,
            port_ids=(member.port.id,),
        )
        for line in I2C_LINES
        for member in ctx.members_with_role(line)
        if flag(member.port, "input_only") or not flag(member.port, "digital_out")
    ]


def _unique_addresses(ctx: NetContext) -> list[Finding]:
    by_address: defaultdict[object, list[tuple[Port, Component]]] = defaultdict(list)
    for member in ctx.members:
        address = member.port.properties.get("address")
        if address is not None:
            by_address[address.value].append((member.port, member.component))
    return [
        error(
            "electronics.i2c_address_conflict",
            f"address {address!r} is used by {', '.join(p.id for p, _ in members)}",
            *(c.id for _, c in members),
            port_ids=[p.id for p, _ in members],
        )
        for address, members in by_address.items()
        if len(members) > 1
    ]


def supply_current_budget(ctx: NetContext) -> list[Finding]:
    """The inputs on a power rail may not draw more than its outputs supply."""
    outputs = [m for m in ctx.members if m.port.port_type == POWER_OUTPUT]
    inputs = [m for m in ctx.members if m.port.port_type == POWER_INPUT]
    supply = _total(quantity(m.port, "max_current") for m in outputs)
    draw = _total(quantity(m.port, "current_draw") for m in inputs)
    if draw <= supply:
        return []
    return [
        error(
            "electronics.rail_budget_exceeded",
            f"rail {ctx.net.id} draws {draw:g} A but its supply gives {supply:g} A",
            *(m.component.id for m in outputs),
            port_ids=[m.port.id for m in outputs],
        )
    ]


def _total(values: Iterable[Quantity | None]) -> float:
    """Sum currents in amperes, compared through pint."""
    return sum(float(v.to_pint().to("ampere").magnitude) for v in values if v is not None)
