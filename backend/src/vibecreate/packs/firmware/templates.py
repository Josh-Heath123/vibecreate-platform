"""Peripheral templates and the library allowlist.

A :class:`PeripheralTemplate` is the C++ for one peripheral role, as ``string.Template``
snippets that :mod:`.sources` places into ``src/main.cpp``. ``$name`` is the
peripheral's command or report name (lowercase), ``$NAME`` the same in uppercase for
macros from ``pins.h`` and ``vc_limits.h``.

Templates are keyed by role: ``servo`` for an RC servo on a PWM pin, and
``i2c:<device>`` for an I2C device of that type (the ``device`` property of its I2C
port). Each lists the platforms it is written for and the libraries it uses; a
library outside :data:`ALLOWED_LIBRARIES` (what the firmware image has installed) is a
``firmware.library_not_allowed`` finding before any job runs.
"""

from __future__ import annotations

from dataclasses import dataclass

from vibecreate.core.model.frozen import FrozenDict

ALLOWED_LIBRARIES = frozenset({"ESP32Servo", "Adafruit SHT31 Library", "Adafruit BusIO"})
"""Libraries installed in the firmware image (infra/images/firmware/libraries.txt)."""

INSTALLED_PLATFORMS = FrozenDict({"espressif32": "9.0.0"})
"""PlatformIO platforms (and versions) installed in the firmware image."""
NATIVE_PLATFORM = "native@1.2.1"
"""The host-test platform installed in the firmware image."""
FRAMEWORKS = frozenset({"arduino"})
"""Frameworks the templates are written for."""

SERVO = "servo"


def i2c_role(device: str) -> str:
    """The template role of an I2C device type, e.g. ``i2c:sht31``."""
    return f"i2c:{device}"


@dataclass(frozen=True)
class PeripheralTemplate:
    """The C++ snippets for one peripheral role (see the module docstring)."""

    platforms: frozenset[str]
    libraries: tuple[str, ...]
    includes: str
    globals: str
    setup: str
    handler: str
    read: str
    protocol: str


SERVO_TEMPLATE = PeripheralTemplate(
    platforms=frozenset({"espressif32"}),
    libraries=("ESP32Servo",),
    includes="#include <ESP32Servo.h>",
    globals=(
        "static Servo servo_$name;\n"
        "static long ${name}_angle = control::clamp(LIMIT_${NAME}_REST_DEG, "
        "LIMIT_${NAME}_MIN_DEG, LIMIT_${NAME}_MAX_DEG);"
    ),
    setup=(
        "  servo_$name.setPeriodHertz(50);\n"
        "  servo_$name.attach(PIN_$NAME, 500, 2400);\n"
        "  servo_$name.write(${name}_angle);"
    ),
    handler=(
        '  if (control::command_is(cmd, "$name")) {\n'
        "    if (!cmd.has_value) {\n"
        '      Serial.println("error $name needs an angle in degrees");\n'
        "      return;\n"
        "    }\n"
        "    ${name}_angle = control::clamp(cmd.value, LIMIT_${NAME}_MIN_DEG, "
        "LIMIT_${NAME}_MAX_DEG);\n"
        "    servo_$name.write(${name}_angle);\n"
        '    Serial.print("ok $name ");\n'
        "    Serial.println(${name}_angle);\n"
        "    return;\n"
        "  }"
    ),
    read='  Serial.print("$name=");\n  Serial.println(${name}_angle);',
    protocol="//   $name <degrees>  move the $name servo (clamped to its range)",
)

SHT31_TEMPLATE = PeripheralTemplate(
    platforms=frozenset({"espressif32"}),
    libraries=("Adafruit SHT31 Library", "Adafruit BusIO"),
    includes="#include <Adafruit_SHT31.h>",
    globals="static Adafruit_SHT31 sensor_$name;",
    setup=(
        "  if (!sensor_$name.begin(I2C_${NAME}_ADDRESS)) {\n"
        '    Serial.println("error $name not found");\n'
        "  }"
    ),
    handler="",
    read=(
        '  Serial.print("$name.temperature_c=");\n'
        "  Serial.println(sensor_$name.readTemperature(), 2);\n"
        '  Serial.print("$name.humidity_pct=");\n'
        "  Serial.println(sensor_$name.readHumidity(), 2);"
    ),
    protocol="//   read             includes $name temperature and humidity",
)

DEFAULT_TEMPLATES: FrozenDict[str, PeripheralTemplate] = FrozenDict(
    {SERVO: SERVO_TEMPLATE, i2c_role("sht31"): SHT31_TEMPLATE}
)
