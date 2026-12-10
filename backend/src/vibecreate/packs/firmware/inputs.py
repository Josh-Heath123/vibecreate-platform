"""The firmware generator's read step: what a firmware module drives, from the model.

Starting at a ``firmware.module`` component, :func:`firmware_inputs` finds:

- **the MCU**: the one component the module ``depends_on`` that has GPIO ports (ports
  with a ``gpio`` property). Its ``firmware_platform``, ``firmware_board`` and
  ``firmware_framework`` parameters say how to build;
- **servos**: every connection from an MCU GPIO port to a port of type
  ``electrical.pwm_input`` whose ``protocol`` is ``servo``. The pin number is the GPIO
  port's ``gpio`` property; a pin marked ``input_only`` is an error. The servo's range
  is the ``command_range`` property of its PWM input (the design value, ADR-0011). It
  must lie within a hobby servo's 0 to 180 degrees (``firmware.range_outside_travel``,
  never silently trimmed); a servo input without one is a ``firmware.input_missing``
  error. Its rest position is the middle of the range.
  Requirements are not read: they check the design, the firmware follows it. Its command
  name is the component's name without the word "servo" ("Gripper servo" -> ``gripper``);
- **I2C devices**: every ``electrical.i2c_bus`` net with MCU GPIO members. Its members
  with the ``sda`` and ``scl`` roles are the GPIO ports; each ``electrical.i2c_target`` member
  with a ``device`` property that has a template is read (address from ``address``);
- the module's ``log_interval`` parameter, if any: the period of the automatic report.

Pin data arrives only through port properties and net member roles, whose names are a
convention shared with the electronics pack: this pack never imports it. Peripherals
without a template are listed in ``unsupported`` and left out. Everything else missing
or inconsistent is a finding.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from vibecreate.core.model.nodes import Component, Net, Port, QuantityRange
from vibecreate.core.model.project import ProjectVersion, linked
from vibecreate.core.model.units import Quantity, check_dimension
from vibecreate.core.validation.findings import Finding, error
from vibecreate.packs.firmware.templates import (
    ALLOWED_LIBRARIES,
    FRAMEWORKS,
    INSTALLED_PLATFORMS,
    SERVO,
    PeripheralTemplate,
    i2c_role,
)

MODULE = "firmware.module"
PWM_INPUT = "electrical.pwm_input"
I2C_BUS = "electrical.i2c_bus"
I2C_TARGET = "electrical.i2c_target"
SERVO_PROTOCOL = "servo"
COMMAND_RANGE = "command_range"
"""The PWM input property holding the angles a servo is commanded across."""
SERVO_TRAVEL_DEG = (0, 180)
"""A hobby servo's full travel: the commanded range must lie within it."""
RESERVED_COMMANDS = frozenset({"read", "help"})
MAX_NAME = 15
"""Longest command name the serial parser accepts (control.h ``kMaxName``)."""


@dataclass(frozen=True)
class ServoInput:
    """One servo: its command name, pin, range and where each came from."""

    component_id: str
    name: str
    gpio: int
    min_deg: int
    max_deg: int
    rest_deg: int
    wire_id: str
    range_port_id: str
    """The servo input port whose ``command_range`` gives the range."""


@dataclass(frozen=True)
class I2cDevice:
    """One I2C device with a template."""

    component_id: str
    name: str
    device: str
    address: int


@dataclass(frozen=True)
class I2cBus:
    """An I2C bus: its SDA and SCL pins and the devices read on it."""

    net_id: str
    sda: int
    scl: int
    devices: tuple[I2cDevice, ...]


@dataclass(frozen=True)
class FirmwareInputs:
    """Everything the firmware project is generated from, and the nodes it came from.

    ``read`` is every node read; ``tests_read`` the subset the host tests depend on (the
    module and the servos: command names and commanded ranges, not pins).
    """

    firmware_id: str
    firmware_name: str
    mcu_id: str
    platform: str
    board: str
    framework: str
    servos: tuple[ServoInput, ...]
    buses: tuple[I2cBus, ...]
    report_interval_ms: int | None
    roles: tuple[str, ...]
    unsupported: tuple[str, ...]
    read: frozenset[str]
    tests_read: frozenset[str]


def command_name(name: str) -> str:
    """A command name from a component name: ``"Gripper servo"`` -> ``gripper``."""
    words = re.findall(r"[a-z0-9]+", name.lower())
    kept = [w for w in words if w != "servo"] or words
    return "_".join(kept)


@dataclass
class _Reader:
    version: ProjectVersion
    templates: dict[str, PeripheralTemplate]
    findings: list[Finding] = field(default_factory=list)
    read: set[str] = field(default_factory=set)
    tests_read: set[str] = field(default_factory=set)
    roles: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)

    def fail(self, code: str, message: str, *node_ids: str, port_ids: tuple[str, ...] = ()) -> None:
        self.findings.append(error(code, message, *node_ids, port_ids=port_ids))

    def use(self, role: str, node_id: str) -> bool:
        """Record that ``role`` is used; False (and a finding) if it has no template."""
        template = self.templates.get(role)
        if template is None:
            return False
        unlisted = sorted(set(template.libraries) - ALLOWED_LIBRARIES)
        if unlisted:
            self.fail(
                "firmware.library_not_allowed",
                f"template {role!r} needs {', '.join(unlisted)}, which the firmware image "
                "does not have",
                node_id,
            )
        if role not in self.roles:
            self.roles.append(role)
        return True


def _gpio(port: Port) -> int | None:
    parameter = port.properties.get("gpio")
    return parameter.value if parameter and isinstance(parameter.value, int) else None


def _flag(port: Port, name: str) -> bool:
    parameter = port.properties.get(name)
    return parameter is not None and parameter.value is True


def _string(component: Component, name: str) -> str | None:
    parameter = component.parameters.get(name)
    return parameter.value if parameter and isinstance(parameter.value, str) else None


def firmware_inputs(
    version: ProjectVersion, firmware_id: str, templates: dict[str, PeripheralTemplate]
) -> FirmwareInputs | list[Finding]:
    """Read the firmware module ``firmware_id`` (see the module docstring)."""
    r = _Reader(version, templates)
    module = version.node(firmware_id)
    if not isinstance(module, Component) or module.kind != MODULE:
        return [error("firmware.not_a_module", f"{firmware_id} is not a {MODULE}", firmware_id)]
    r.read.add(module.id)
    r.tests_read.add(module.id)
    mcu = _mcu(r, module)
    if mcu is None:
        return r.findings
    servos = _servos(r, mcu)
    buses = _buses(r, mcu)
    target = _target(r, mcu)
    interval = _interval(r, module)
    _check_names(r, module, servos, buses)
    if r.findings or target is None:
        return r.findings
    platform, board, framework = target
    return FirmwareInputs(
        firmware_id=module.id,
        firmware_name=module.name,
        mcu_id=mcu.id,
        platform=platform,
        board=board,
        framework=framework,
        servos=servos,
        buses=buses,
        report_interval_ms=interval,
        roles=tuple(r.roles),
        unsupported=tuple(r.unsupported),
        read=frozenset(r.read),
        tests_read=frozenset(r.tests_read),
    )


def _check_names(
    r: _Reader, module: Component, servos: tuple[ServoInput, ...], buses: tuple[I2cBus, ...]
) -> None:
    """Names become C identifiers and, for servos, serial commands."""
    names = [s.name for s in servos] + [d.name for b in buses for d in b.devices]
    for name in sorted(set(names)):
        if names.count(name) > 1 or name in RESERVED_COMMANDS:
            r.fail(
                "firmware.name_conflict",
                f"two peripherals, or a peripheral and a built-in command, are named {name!r}",
                module.id,
            )
        elif not re.fullmatch(r"[a-z][a-z0-9_]*", name):
            r.fail("firmware.bad_name", f"{name!r} must start with a letter", module.id)
    for servo in servos:
        if len(servo.name) > MAX_NAME:
            r.fail(
                "firmware.bad_name",
                f"command {servo.name!r} is longer than {MAX_NAME} characters; shorten the "
                f"name of {servo.component_id}",
                servo.component_id,
            )


def _mcu(r: _Reader, module: Component) -> Component | None:
    mcus = [
        node
        for node in linked(r.version, module.id, "depends_on")
        if isinstance(node, Component) and any(_gpio(p) is not None for p in node.ports)
    ]
    if len(mcus) != 1:
        found = ", ".join(sorted(m.id for m in mcus)) or "none"
        r.fail(
            "firmware.mcu_not_found",
            f"{module.id} must depend on exactly one component with GPIO ports (found {found})",
            module.id,
        )
        return None
    r.read.add(mcus[0].id)
    return mcus[0]


def _target(r: _Reader, mcu: Component) -> tuple[str, str, str] | None:
    values = [_string(mcu, f"firmware_{n}") for n in ("platform", "board", "framework")]
    platform, board, framework = values
    if platform is None or board is None or framework is None:
        r.fail(
            "firmware.target_missing",
            f"{mcu.id} needs firmware_platform, firmware_board and firmware_framework",
            mcu.id,
        )
        return None
    if platform not in INSTALLED_PLATFORMS:
        r.fail(
            "firmware.platform_not_installed",
            f"{mcu.id}: platform {platform!r} is not installed in the firmware image "
            f"(installed: {', '.join(sorted(INSTALLED_PLATFORMS))})",
            mcu.id,
        )
    if framework not in FRAMEWORKS:
        r.fail("firmware.framework_unsupported", f"{mcu.id}: framework {framework!r}", mcu.id)
    for role in r.roles:
        if platform not in r.templates[role].platforms:
            r.fail(
                "firmware.no_template",
                f"template {role!r} is not written for platform {platform!r}",
                mcu.id,
            )
    return platform, board, framework


def _servos(r: _Reader, mcu: Component) -> tuple[ServoInput, ...]:
    owners = r.version.port_owners()
    gpio_ports = {p.id: p for p in mcu.ports if _gpio(p) is not None}
    servos: list[ServoInput] = []
    for wire in r.version.connections():
        ends = (wire.port_a, wire.port_b)
        pin_id = next((p for p in ends if p in gpio_ports), None)
        if pin_id is None:
            continue
        other_id = wire.port_b if pin_id == wire.port_a else wire.port_a
        owner = owners.get(other_id)
        other = owner.port(other_id) if owner else None
        if owner is None or other is None:
            continue
        protocol = other.properties.get("protocol")
        if other.port_type != PWM_INPUT or protocol is None or protocol.value != SERVO_PROTOCOL:
            r.unsupported.append(f"{owner.id} ({other.port_type} on {pin_id})")
            continue
        if not r.use(SERVO, owner.id):
            r.unsupported.append(f"{owner.id} (no servo template)")
            continue
        pin = gpio_ports[pin_id]
        r.read.update((wire.id, owner.id))
        r.tests_read.add(owner.id)
        if _flag(pin, "input_only") or not _flag(pin, "pwm"):
            r.fail(
                "firmware.pin_not_output",
                f"{pin.name or pin.id} cannot drive the servo signal of {owner.id}",
                mcu.id,
                owner.id,
                port_ids=(pin.id,),
            )
            continue
        servos.append(_servo(r, owner, pin, other, wire.id))
    return tuple(sorted(servos, key=lambda s: s.name))


def _degrees(quantity: Quantity) -> float | None:
    if not check_dimension(quantity, "angle"):
        return None
    return float(quantity.to_pint().to("degree").magnitude)


def _servo(r: _Reader, servo: Component, pin: Port, signal: Port, wire_id: str) -> ServoInput:
    low, high = SERVO_TRAVEL_DEG
    parameter = signal.properties.get(COMMAND_RANGE)
    commanded = parameter.value if parameter is not None else None
    if not isinstance(commanded, QuantityRange):
        r.fail(
            "firmware.input_missing",
            f"{signal.id} of {servo.id} needs a {COMMAND_RANGE!r} (a range of angles) to set "
            "the servo's limits",
            servo.id,
            port_ids=(signal.id,),
        )
    elif not (check_dimension(commanded.min, "angle") and check_dimension(commanded.max, "angle")):
        r.fail(
            "firmware.range_not_an_angle",
            f"{signal.id}.{COMMAND_RANGE} of {servo.id} is not a range of angles",
            servo.id,
            port_ids=(signal.id,),
        )
    else:
        wanted_low = round(_degrees(commanded.min) or 0)
        wanted_high = round(_degrees(commanded.max) or 0)
        if wanted_low < low or wanted_high > high:
            r.fail(
                "firmware.range_outside_travel",
                f"{signal.id}.{COMMAND_RANGE} of {servo.id} is {wanted_low} to {wanted_high} "
                f"degrees, outside the servo's travel of {low} to {high} degrees",
                servo.id,
                port_ids=(signal.id,),
            )
        else:
            low, high = wanted_low, wanted_high
            if low >= high:
                r.fail(
                    "firmware.servo_range_empty",
                    f"{signal.id}.{COMMAND_RANGE} of {servo.id} is a single angle "
                    f"({low} degrees); the servo needs a range to move across",
                    servo.id,
                    port_ids=(signal.id,),
                )
    gpio = _gpio(pin)
    assert gpio is not None
    return ServoInput(
        component_id=servo.id,
        name=command_name(servo.name),
        gpio=gpio,
        min_deg=low,
        max_deg=high,
        rest_deg=(low + high) // 2,
        wire_id=wire_id,
        range_port_id=signal.id,
    )


def _buses(r: _Reader, mcu: Component) -> tuple[I2cBus, ...]:
    owners = r.version.port_owners()
    gpio_ports = {p.id: p for p in mcu.ports if _gpio(p) is not None}
    buses: list[I2cBus] = []
    for net in r.version.nets():
        if net.net_type != I2C_BUS or not set(net.port_ids) & gpio_ports.keys():
            continue
        devices = _devices(r, net, owners)
        if not devices:
            continue
        lines = [_line(r, net, name, gpio_ports) for name in ("sda", "scl")]
        sda, scl = lines
        r.read.add(net.id)
        if sda is not None and scl is not None:
            buses.append(I2cBus(net_id=net.id, sda=sda, scl=scl, devices=devices))
    if len(buses) > 1:
        r.fail(
            "firmware.too_many_i2c_buses",
            "the templates drive one I2C bus (Wire); found " + ", ".join(b.net_id for b in buses),
            mcu.id,
        )
    return tuple(buses)


def _line(r: _Reader, net: Net, name: str, gpio_ports: dict[str, Port]) -> int | None:
    """The GPIO number of the one MCU member with role ``name`` (``sda`` or ``scl``)."""
    ports = [gpio_ports[p] for p in net.ports_with_role(name) if p in gpio_ports]
    if len(ports) != 1:
        r.fail(
            "firmware.i2c_pins_missing",
            f"{net.id} needs exactly one MCU GPIO member with role {name!r} (found {len(ports)})",
            net.id,
        )
        return None
    port = ports[0]
    if _flag(port, "input_only"):
        r.fail(
            "firmware.pin_not_output",
            f"{port.name or port.id} cannot be I2C {name.upper()}",
            net.id,
            port_ids=(port.id,),
        )
        return None
    return _gpio(port)


def _devices(r: _Reader, net: Net, owners: dict[str, Component]) -> tuple[I2cDevice, ...]:
    devices: list[I2cDevice] = []
    for port_id in net.port_ids:
        owner = owners.get(port_id)
        port = owner.port(port_id) if owner else None
        if owner is None or port is None or port.port_type != I2C_TARGET:
            continue
        device = port.properties.get("device")
        address = port.properties.get("address")
        if device is None or not isinstance(device.value, str):
            r.unsupported.append(f"{owner.id} (I2C device type not given)")
            continue
        if not r.use(i2c_role(device.value), owner.id):
            r.unsupported.append(f"{owner.id} (no template for I2C device {device.value!r})")
            continue
        if address is None or not isinstance(address.value, int):
            r.fail("firmware.i2c_address_missing", f"{port_id} has no address", owner.id)
            continue
        r.read.add(owner.id)
        devices.append(
            I2cDevice(
                component_id=owner.id,
                name=command_name(owner.name),
                device=device.value,
                address=address.value,
            )
        )
    return tuple(sorted(devices, key=lambda d: d.name))


def _interval(r: _Reader, module: Component) -> int | None:
    parameter = module.parameters.get("log_interval")
    if parameter is None:
        return None
    value = parameter.value
    if not isinstance(value, Quantity) or not check_dimension(value, "time"):
        r.fail("firmware.bad_interval", f"{module.id}.log_interval is not a time", module.id)
        return None
    milliseconds = round(float(value.to_pint().to("ms").magnitude))
    if milliseconds <= 0:
        r.fail("firmware.bad_interval", f"{module.id}.log_interval must be positive", module.id)
        return None
    return milliseconds
