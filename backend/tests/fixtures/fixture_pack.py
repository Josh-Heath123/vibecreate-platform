"""A test-only pack: the component kinds, port types and rules that R1 and R3 need.

It registers through the same ``PackRegistry`` API a real pack under ``packs/`` would use.
"""

from __future__ import annotations

from fixtures.builders import DOMAINS
from vibecreate.core.model.nodes import Port
from vibecreate.core.model.units import Quantity, ureg
from vibecreate.core.packs.registry import PackRegistry, PropertySpec
from vibecreate.core.validation.findings import Finding, error

LENGTH = PropertySpec(kind="quantity", dimension="length")
VOLTAGE = PropertySpec(kind="quantity", dimension="voltage")
CURRENT = PropertySpec(kind="quantity", dimension="current")
TORQUE = PropertySpec(kind="quantity", dimension="torque")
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
    "printed_part": {
        "material": STRING,
        "wall_thickness": PropertySpec(kind="quantity", dimension="length", required=False),
    },
    "mcu_board": {},
    "power_supply": {},
    "firmware_module": {},
    "web_app": {},
}

PORT_TYPES: dict[str, dict[str, PropertySpec]] = {
    # Mechanical
    "mechanical.clearance_hole": {"hole_diameter": LENGTH},
    "mechanical.threaded_male": {"thread_diameter": LENGTH},
    "mechanical.threaded_female": {"thread_diameter": LENGTH},
    "mechanical.insert_body": {"outer_diameter": LENGTH},
    "mechanical.insert_boss": {"hole_diameter": LENGTH},
    "mechanical.panel_mount": {"width": LENGTH, "height": LENGTH},
    "mechanical.panel_cutout": {"width": LENGTH, "height": LENGTH},
    "mechanical.lid_joint": {},
    "mechanical.servo_spline": {"teeth": NUMBER},
    "mechanical.horn_mount": {"teeth": NUMBER},
    "mechanical.servo_body": {"size": STRING},
    "mechanical.servo_pocket": {"size": STRING},
    # Electrical
    "electrical.pwm_output": {"logic_level": VOLTAGE},
    "electrical.pwm_input": {"five_volt_only": FLAG},
    "electrical.power_output": {"voltage": VOLTAGE, "max_current": CURRENT},
    "electrical.power_input": {"min_voltage": VOLTAGE, "max_voltage": VOLTAGE},
    "electrical.ground": {},
    # Data
    "data.http_server": {},
    "data.http_client": {},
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
        ("electrical.pwm_output", "electrical.pwm_input"),
        ("electrical.power_output", "electrical.power_input"),
        ("electrical.ground",),
        ("data.http_server", "data.http_client"),
    )
)

FIVE_VOLT_LOGIC_MIN = ureg.Quantity(4.5, "volt")


def register(registry: PackRegistry) -> None:
    """Register everything R1 and R3 need, as a real pack's ``register`` would."""
    for kind, parameters in COMPONENT_KINDS.items():
        registry.register_component_kind(kind, parameters)
    registry.register_process_kind("fdm_print", "Printed on an FDM printer")
    for port_type, properties in PORT_TYPES.items():
        registry.register_port_type(port_type, DOMAINS[port_type.split(".")[0]], properties)
    for rule in (
        port_type_pair,
        power_voltage_range,
        logic_level,
        thread_size,
        clearance,
        matching_values,
    ):
        registry.register_compatibility_rule(rule)


def _ordered(a: Port, b: Port, first_type: str) -> tuple[Port, Port] | None:
    """Return the pair with the ``first_type`` port first, or None if neither has it."""
    if a.port_type == first_type:
        return a, b
    if b.port_type == first_type:
        return b, a
    return None


def _quantity(port: Port, name: str) -> Quantity | None:
    parameter = port.properties.get(name)
    return parameter.value if parameter and isinstance(parameter.value, Quantity) else None


def port_type_pair(a: Port, b: Port) -> list[Finding]:
    """Only listed port-type pairs may connect (rejects, e.g., PWM output to power input)."""
    if frozenset((a.port_type, b.port_type)) in COMPATIBLE_PAIRS:
        return []
    return [
        error(
            "fixture.incompatible_port_types",
            f"{a.port_type} cannot connect to {b.port_type}",
        )
    ]


def power_voltage_range(a: Port, b: Port) -> list[Finding]:
    """A power output's voltage must be inside the power input's range."""
    pair = _ordered(a, b, "electrical.power_output")
    if pair is None or pair[1].port_type != "electrical.power_input":
        return []
    out, inp = pair
    voltage = _quantity(out, "voltage")
    low, high = _quantity(inp, "min_voltage"), _quantity(inp, "max_voltage")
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


def logic_level(a: Port, b: Port) -> list[Finding]:
    """A PWM input flagged ``five_volt_only`` needs a 5 V logic-level output."""
    pair = _ordered(a, b, "electrical.pwm_output")
    if pair is None or pair[1].port_type != "electrical.pwm_input":
        return []
    out, inp = pair
    flag = inp.properties.get("five_volt_only")
    level = _quantity(out, "logic_level")
    if flag is None or flag.value is not True or level is None:
        return []
    if level.to_pint() >= FIVE_VOLT_LOGIC_MIN:
        return []
    return [
        error(
            "fixture.logic_level_too_low",
            f"{level} logic output drives a 5 V-only input",
        )
    ]


def thread_size(a: Port, b: Port) -> list[Finding]:
    """Male and female threads must have the same nominal diameter (M3 into M3)."""
    pair = _ordered(a, b, "mechanical.threaded_male")
    if pair is None or pair[1].port_type != "mechanical.threaded_female":
        return []
    male, female = (_quantity(p, "thread_diameter") for p in pair)
    if male is None or female is None or male.to_pint() == female.to_pint():
        return []
    return [error("fixture.thread_mismatch", f"{male} thread does not fit a {female} thread")]


def clearance(a: Port, b: Port) -> list[Finding]:
    """A clearance hole must be wider than the thread; a cutout must not be smaller than
    the part mounted through it."""
    findings: list[Finding] = []
    pair = _ordered(a, b, "mechanical.clearance_hole")
    if pair is not None and pair[1].port_type == "mechanical.threaded_male":
        hole, thread = _quantity(pair[0], "hole_diameter"), _quantity(pair[1], "thread_diameter")
        if hole and thread and hole.to_pint() <= thread.to_pint():
            findings.append(error("fixture.no_clearance", f"{hole} hole for a {thread} thread"))
    pair = _ordered(a, b, "mechanical.panel_cutout")
    if pair is not None and pair[1].port_type == "mechanical.panel_mount":
        for name in ("width", "height"):
            cut, part = _quantity(pair[0], name), _quantity(pair[1], name)
            if cut and part and cut.to_pint() < part.to_pint():
                findings.append(
                    error("fixture.cutout_too_small", f"cutout {name} {cut} < part {part}")
                )
    return findings


def matching_values(a: Port, b: Port) -> list[Finding]:
    """Servo splines and horn mounts need equal teeth; servo bodies and pockets equal size."""
    for first, second, name in (
        ("mechanical.servo_spline", "mechanical.horn_mount", "teeth"),
        ("mechanical.servo_body", "mechanical.servo_pocket", "size"),
    ):
        pair = _ordered(a, b, first)
        if pair is None or pair[1].port_type != second:
            continue
        x, y = (p.properties.get(name) for p in pair)
        if x is not None and y is not None and x.value != y.value:
            return [error("fixture.mismatch", f"{name} {x.value!r} does not match {y.value!r}")]
    return []
