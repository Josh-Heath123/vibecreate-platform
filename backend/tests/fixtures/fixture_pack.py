"""A test-only pack: what R1-R3 need that no real pack provides yet.

It registers through the same ``PackRegistrar`` API a real pack under ``packs/`` uses.
The real ``mechanical`` and ``fdm`` packs provide the enclosure kinds, port and connection
types, their rules and the print process; :func:`register_all` registers all three.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from vibecreate.core.model.nodes import Component, Domain, Port
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.model.units import Quantity, ureg
from vibecreate.core.packs.registry import (
    ConnectionContext,
    NetContext,
    PackRegistrar,
    PackRegistry,
    PropertySpec,
    ValidatorContext,
)
from vibecreate.core.validation.findings import Finding, error
from vibecreate.packs import fdm, mechanical

PACK = "fixture"

LENGTH = PropertySpec(kind="quantity", dimension="length")
VOLTAGE = PropertySpec(kind="quantity", dimension="voltage")
CURRENT = PropertySpec(kind="quantity", dimension="current")
TORQUE = PropertySpec(kind="quantity", dimension="torque")
TIME = PropertySpec(kind="quantity", dimension="time", required=False)
NUMBER = PropertySpec(kind="number")
STRING = PropertySpec(kind="string")
FLAG = PropertySpec(kind="boolean", required=False)

COMPONENT_KINDS: dict[str, dict[str, PropertySpec]] = {
    "purchased_part.display": {},
    "purchased_part.button": {},
    "purchased_part.servo": {"stall_torque": TORQUE},
    "purchased_part.sensor": {},
    "purchased_part.rtc": {},
    "purchased_part.sd_card": {},
    "purchased_part.motor": {},
    "purchased_part.pulley": {},
    "purchased_part.belt": {},
    "carriage": {},
    "mcu_board": {},
    "power_supply": {},
    "regulator": {},
    "firmware_module": {"log_interval": TIME},
    "web_app": {},
}

PORT_TYPES: dict[str, dict[str, PropertySpec]] = {
    # Mechanical (the enclosure port types are in packs/mechanical)
    "mechanical.servo_spline": {"teeth": NUMBER},
    "mechanical.horn_mount": {"teeth": NUMBER},
    "mechanical.servo_body": {"size": STRING},
    "mechanical.servo_pocket": {"size": STRING},
    "mechanical.shaft": {"bore": LENGTH},
    "mechanical.bore": {"bore": LENGTH},
    "mechanical.belt_drive": {"pitch": LENGTH},
    "mechanical.belt": {"pitch": LENGTH},
    # Electrical
    "electrical.pwm_output": {"logic_level": VOLTAGE},
    "electrical.pwm_input": {"five_volt_only": FLAG},
    "electrical.power_output": {"voltage": VOLTAGE, "max_current": CURRENT},
    "electrical.power_input": {
        "min_voltage": VOLTAGE,
        "max_voltage": VOLTAGE,
        "current_draw": PropertySpec(kind="quantity", dimension="current", required=False),
    },
    "electrical.ground": {},
    "electrical.i2c_controller": {},
    "electrical.i2c_target": {"address": NUMBER},
    "electrical.spi_controller": {},
    "electrical.spi_target": {},
    # Data
    "data.http_server": {},
    "data.http_client": {},
}

MAX_CONNECTIONS: dict[str, int] = {"electrical.spi_target": 1}

COUPLED_CONNECTION_TYPES: dict[str, tuple[Domain, str]] = {
    "mechanical.shaft_fit": ("mechanical", "bore"),
    "mechanical.belt_mesh": ("mechanical", "pitch"),
}

BOUNDARY_CONNECTION_TYPES: dict[str, Domain] = {
    "mechanical.spline": "mechanical",
    "mechanical.pocket_fit": "mechanical",
    "electrical.wire": "electrical",
    "data.http": "data",
}

COMPATIBLE_PAIRS: frozenset[frozenset[str]] = frozenset(
    frozenset(pair)
    for pair in (
        ("mechanical.clearance_hole", "mechanical.threaded_male"),
        ("mechanical.threaded_male", "mechanical.threaded_female"),
        ("mechanical.insert_body", "mechanical.insert_boss"),
        ("mechanical.panel_mount", "mechanical.panel_cutout"),
        ("mechanical.lid_joint",),
        ("mechanical.servo_spline", "mechanical.horn_mount"),
        ("mechanical.servo_body", "mechanical.servo_pocket"),
        ("mechanical.shaft", "mechanical.bore"),
        ("mechanical.belt_drive", "mechanical.belt"),
        ("electrical.pwm_output", "electrical.pwm_input"),
        ("electrical.power_output", "electrical.power_input"),
        ("electrical.ground",),
        ("electrical.spi_controller", "electrical.spi_target"),
        ("data.http_server", "data.http_client"),
    )
)

FIVE_VOLT_LOGIC_MIN = ureg.Quantity(4.5, "volt")


def register_all(registry: PackRegistry, profiles: fdm.Profiles | None = None) -> None:
    """Register the mechanical and fdm packs and this fixture pack: everything R1-R3 need."""
    mechanical.register(registry.for_pack(mechanical.PACK))
    fdm.register(registry.for_pack(fdm.PACK), profiles)
    register(registry)


def register(registry: PackRegistry) -> None:
    """Register what no real pack provides yet, as a real pack's ``register`` would."""
    pack = registry.for_pack(PACK)
    for kind, parameters in COMPONENT_KINDS.items():
        pack.component_kind(kind, parameters)
    for port_type, properties in PORT_TYPES.items():
        domain = _domain(port_type)
        pack.port_type(port_type, domain, properties, MAX_CONNECTIONS.get(port_type))
    for name, (domain, coupled_on) in COUPLED_CONNECTION_TYPES.items():
        pack.connection_type(name, [domain], "coupled", [coupled_on])
    for name, domain in BOUNDARY_CONNECTION_TYPES.items():
        pack.connection_type(name, [domain])
    pack.net_type(
        "electrical.i2c_bus",
        ["electrical.i2c_controller", "electrical.i2c_target"],
        validator=unique_i2c_addresses,
    )
    pack.net_type(
        "electrical.power_rail",
        ["electrical.power_output", "electrical.power_input"],
        validator=supply_current_budget,
    )
    pack.net_type("electrical.ground_net", ["electrical.ground"])
    _register_rules(pack)
    pack.validator("port_pairs", port_type_pairs)


def _register_rules(pack: PackRegistrar) -> None:
    pack.compatibility_rule("electrical.power_output", "electrical.power_input", voltage_range)
    pack.compatibility_rule("electrical.pwm_output", "electrical.pwm_input", logic_level)
    pack.compatibility_rule("mechanical.servo_spline", "mechanical.horn_mount", same_teeth)
    pack.compatibility_rule("mechanical.servo_body", "mechanical.servo_pocket", same_size)


def _domain(port_type: str) -> Domain:
    prefix = port_type.split(".")[0]
    domains: dict[str, Domain] = {
        "mechanical": "mechanical",
        "electrical": "electrical",
        "data": "data",
    }
    return domains[prefix]


def _quantity(port: Port, name: str) -> Quantity | None:
    parameter = port.properties.get(name)
    return parameter.value if parameter and isinstance(parameter.value, Quantity) else None


# --- Model-level validator -------------------------------------------------------------


def port_type_pairs(version: ProjectVersion, ctx: ValidatorContext) -> list[Finding]:
    """Only listed port-type pairs may connect (rejects, e.g., PWM output to power input)."""
    findings: list[Finding] = []
    ports = version.ports_by_id()
    for connection in version.connections():
        a, b = ports.get(connection.port_a), ports.get(connection.port_b)
        if a is None or b is None or {a.id, b.id} & ctx.invalid_ports:
            continue
        if ctx.port_types[a.port_type].domain != ctx.port_types[b.port_type].domain:
            continue  # core reports connection.domain_mismatch
        if frozenset((a.port_type, b.port_type)) not in COMPATIBLE_PAIRS:
            owners = ctx.port_owners
            findings.append(
                error(
                    "fixture.incompatible_port_types",
                    f"{a.port_type} cannot connect to {b.port_type}",
                    connection.id,
                    owners[a.id].id,
                    owners[b.id].id,
                    port_ids=(a.id, b.id),
                )
            )
    return findings


# --- Compatibility rules (port_a has the first registered port type) -------------------


def voltage_range(ctx: ConnectionContext) -> list[Finding]:
    """A power output's voltage must be inside the power input's range."""
    voltage = _quantity(ctx.port_a, "voltage")
    low, high = _quantity(ctx.port_b, "min_voltage"), _quantity(ctx.port_b, "max_voltage")
    if voltage is None or low is None or high is None:
        return []
    if low.to_pint() <= voltage.to_pint() <= high.to_pint():
        return []
    return [
        error(
            "fixture.voltage_out_of_range",
            f"supply {voltage} is outside the input range {low} to {high}",
        )
    ]


def logic_level(ctx: ConnectionContext) -> list[Finding]:
    """A PWM input flagged ``five_volt_only`` needs a 5 V logic-level output."""
    flag = ctx.port_b.properties.get("five_volt_only")
    level = _quantity(ctx.port_a, "logic_level")
    if flag is None or flag.value is not True or level is None:
        return []
    if level.to_pint() >= FIVE_VOLT_LOGIC_MIN:
        return []
    return [error("fixture.logic_level_too_low", f"{level} logic output drives a 5 V-only input")]


def _same(ctx: ConnectionContext, name: str) -> list[Finding]:
    x, y = (p.properties.get(name) for p in (ctx.port_a, ctx.port_b))
    if x is not None and y is not None and x.value != y.value:
        return [error("fixture.mismatch", f"{name} {x.value!r} does not match {y.value!r}")]
    return []


def same_teeth(ctx: ConnectionContext) -> list[Finding]:
    """Servo splines and horn mounts need equal teeth."""
    return _same(ctx, "teeth")


def same_size(ctx: ConnectionContext) -> list[Finding]:
    """Servo bodies and pockets need the same size."""
    return _same(ctx, "size")


# --- Net validators --------------------------------------------------------------------


def unique_i2c_addresses(ctx: NetContext) -> list[Finding]:
    """No two targets on one I2C bus may share an address."""
    by_address: defaultdict[object, list[tuple[Port, Component]]] = defaultdict(list)
    for member in ctx.members:
        address = member.port.properties.get("address")
        if address is not None:
            by_address[address.value].append((member.port, member.component))
    return [
        error(
            "fixture.i2c_address_conflict",
            f"address {address!r} is used by {', '.join(p.id for p, _ in members)}",
            *(c.id for _, c in members),
            port_ids=[p.id for p, _ in members],
        )
        for address, members in by_address.items()
        if len(members) > 1
    ]


def supply_current_budget(ctx: NetContext) -> list[Finding]:
    """The inputs on a power rail may not draw more than its outputs supply."""
    outputs = [m for m in ctx.members if m.port.port_type == "electrical.power_output"]
    inputs = [m for m in ctx.members if m.port.port_type == "electrical.power_input"]
    supply = _total(_quantity(m.port, "max_current") for m in outputs)
    draw = _total(_quantity(m.port, "current_draw") for m in inputs)
    if draw <= supply:
        return []
    return [
        error(
            "fixture.rail_budget_exceeded",
            f"rail {ctx.net.id} draws {draw:g} A but its supply gives {supply:g} A",
            *(m.component.id for m in outputs),
            port_ids=[m.port.id for m in outputs],
        )
    ]


def _total(values: Iterable[Quantity | None]) -> float:
    """Sum currents in amperes, compared through pint."""
    return sum(float(v.to_pint().to("ampere").magnitude) for v in values if v is not None)
