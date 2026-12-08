"""A test-only pack: the kinds, port, connection and net types and rules R1-R3 need.

It registers through the same ``PackRegistrar`` API a real pack under ``packs/`` would use.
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
    "purchased_part.board": {},
    "purchased_part.display": {},
    "purchased_part.button": {},
    "purchased_part.screw": {"length": LENGTH},
    "purchased_part.heat_set_insert": {},
    "purchased_part.servo": {"stall_torque": TORQUE},
    "purchased_part.sensor": {},
    "purchased_part.rtc": {},
    "purchased_part.sd_card": {},
    "purchased_part.motor": {},
    "purchased_part.pulley": {},
    "purchased_part.belt": {},
    "printed_part": {
        "material": STRING,
        "wall_thickness": PropertySpec(kind="quantity", dimension="length", required=False),
        "max_extent": PropertySpec(kind="quantity", dimension="length", required=False),
    },
    "carriage": {},
    "mcu_board": {},
    "power_supply": {},
    "regulator": {},
    "firmware_module": {"log_interval": TIME},
    "web_app": {},
}

PORT_TYPES: dict[str, dict[str, PropertySpec]] = {
    # Mechanical
    "mechanical.clearance_hole": {"hole_diameter": LENGTH, "thread": STRING},
    "mechanical.threaded_male": {"thread": STRING},
    "mechanical.threaded_female": {"thread": STRING},
    "mechanical.insert_body": {"outer_diameter": LENGTH},
    # Named like the insert's property: press fits are coupled on outer_diameter.
    "mechanical.insert_boss": {"outer_diameter": LENGTH},
    "mechanical.panel_mount": {"width": LENGTH, "height": LENGTH},
    "mechanical.panel_cutout": {"width": LENGTH, "height": LENGTH},
    "mechanical.lid_joint": {},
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
    "mechanical.fastened": ("mechanical", "thread"),
    "mechanical.press_fit": ("mechanical", "outer_diameter"),
    "mechanical.shaft_fit": ("mechanical", "bore"),
    "mechanical.belt_mesh": ("mechanical", "pitch"),
}

BOUNDARY_CONNECTION_TYPES: dict[str, Domain] = {
    "mechanical.panel_mount": "mechanical",
    "mechanical.snap_fit": "mechanical",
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


def register(registry: PackRegistry) -> None:
    """Register everything R1, R2 and R3 need, as a real pack's ``register`` would."""
    pack = registry.for_pack(PACK)
    for kind, parameters in COMPONENT_KINDS.items():
        pack.component_kind(kind, parameters)
    pack.process_kind("fdm_print", "Printed on an FDM printer")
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
    pack.compatibility_rule("mechanical.threaded_male", "mechanical.threaded_female", same_thread)
    pack.compatibility_rule("mechanical.clearance_hole", "mechanical.threaded_male", same_thread)
    pack.compatibility_rule("mechanical.clearance_hole", "mechanical.threaded_male", clearance)
    pack.compatibility_rule("mechanical.panel_cutout", "mechanical.panel_mount", cutout_size)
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


def _nominal_diameter(thread: str) -> Quantity | None:
    """``"M3"`` -> 3 mm; None if the designation is not a metric thread."""
    try:
        return Quantity(value=float(thread.removeprefix("M")), unit="mm")
    except ValueError:
        return None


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


def same_thread(ctx: ConnectionContext) -> list[Finding]:
    """Both sides name the same thread (an M3 screw into an M3 insert or M3 hole)."""
    a, b = (p.properties["thread"].value for p in (ctx.port_a, ctx.port_b))
    if a == b:
        return []
    return [error("fixture.thread_mismatch", f"{a} thread does not fit {b}")]


def clearance(ctx: ConnectionContext) -> list[Finding]:
    """A clearance hole must be wider than the thread's nominal diameter."""
    hole = _quantity(ctx.port_a, "hole_diameter")
    thread = ctx.port_b.properties["thread"].value
    nominal = _nominal_diameter(str(thread))
    if hole is None or nominal is None or hole.to_pint() > nominal.to_pint():
        return []
    return [error("fixture.no_clearance", f"{hole} hole for an {thread} thread")]


def cutout_size(ctx: ConnectionContext) -> list[Finding]:
    """A cutout must not be smaller than the part mounted through it."""
    findings: list[Finding] = []
    for name in ("width", "height"):
        cut, part = _quantity(ctx.port_a, name), _quantity(ctx.port_b, name)
        if cut and part and cut.to_pint() < part.to_pint():
            findings.append(error("fixture.cutout_too_small", f"cutout {name} {cut} < part {part}"))
    return findings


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
