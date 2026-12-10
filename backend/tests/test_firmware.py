"""The firmware pack without Docker: reading the model, the generated project, the
source archive, and the generator with a fake job."""

from __future__ import annotations

import io
import re
import tarfile
from dataclasses import replace
from importlib import resources
from pathlib import Path

import pytest

from fixtures.fake_firmware import (
    broken_build,
    failing_tests,
    fake_firmware,
    sources,
    tampered_archive,
)
from fixtures.firmware import generate, set_pan_range, set_pan_requirement, sha, stale
from fixtures.generation import artefacts
from fixtures.wiring import PAN_SIGNAL, apply_update, move_wire, net
from vibecreate.core.jobs.runner import FakeJobRunner
from vibecreate.core.model.changes import ChangeSet, apply_change_set
from vibecreate.core.model.dependencies import is_artefact_stale
from vibecreate.core.model.nodes import Component, NetMember, Parameters, Requirement
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.registry import PackRegistry
from vibecreate.core.storage import LocalArtefactStore
from vibecreate.core.validation.findings import Finding
from vibecreate.packs.firmware import FIRMWARE_IMAGE, make_generator
from vibecreate.packs.firmware.generator import excerpt, log_sections
from vibecreate.packs.firmware.inputs import FirmwareInputs, command_name, firmware_inputs
from vibecreate.packs.firmware.sources import project_files, source_archive
from vibecreate.packs.firmware.templates import (
    DEFAULT_TEMPLATES,
    SERVO,
    SERVO_TEMPLATE,
    PeripheralTemplate,
)

TEMPLATES: dict[str, PeripheralTemplate] = dict(DEFAULT_TEMPLATES)


@pytest.fixture
def store(tmp_path: Path) -> LocalArtefactStore:
    return LocalArtefactStore(tmp_path / "artefacts")


def read(version: ProjectVersion) -> FirmwareInputs:
    inputs = firmware_inputs(version, "cmp_firmware", TEMPLATES)
    assert isinstance(inputs, FirmwareInputs), inputs
    return inputs


def read_findings(version: ProjectVersion) -> list[str]:
    inputs = firmware_inputs(version, "cmp_firmware", TEMPLATES)
    assert isinstance(inputs, list), inputs
    return [f.code for f in inputs]


def files(version: ProjectVersion) -> dict[str, str]:
    return {p: d.decode() for p, d in project_files(read(version), TEMPLATES).items()}


def generated(
    version: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> ProjectVersion:
    change_set = generate(version, registry, store)
    assert isinstance(change_set, ChangeSet), change_set
    result = apply_change_set(version, change_set, registry)
    assert result.version is not None, result.findings
    return result.version


# --- Reading the model -----------------------------------------------------------------


def test_reads_r3(r3: ProjectVersion) -> None:
    inputs = read(r3)

    assert (inputs.mcu_id, inputs.platform, inputs.board) == ("cmp_mcu", "espressif32", "esp32dev")
    assert [(s.name, s.gpio, s.min_deg, s.max_deg, s.rest_deg) for s in inputs.servos] == [
        ("pan", 18, 0, 180, 90),
        ("tilt", 19, 0, 90, 45),
    ]
    assert inputs.buses == ()
    assert inputs.report_interval_ms is None
    assert inputs.read == {
        "cmp_firmware",
        "cmp_mcu",
        "cmp_servo_pan",
        "cmp_servo_tilt",
        "con_mcu_gpio_18__servo_pan_signal",
        "con_mcu_gpio_19__servo_tilt_signal",
    }
    # The host tests use names and commanded ranges, not pins.
    assert inputs.tests_read == {"cmp_firmware", "cmp_servo_pan", "cmp_servo_tilt"}
    assert [s.range_port_id for s in inputs.servos] == [
        "prt_servo_pan_signal",
        "prt_servo_tilt_signal",
    ]


def test_reads_r2(r2: ProjectVersion) -> None:
    inputs = read(r2)

    assert inputs.servos == ()
    [bus] = inputs.buses
    assert (bus.net_id, bus.sda, bus.scl) == ("net_i2c", 21, 22)
    assert [(d.component_id, d.device, d.address) for d in bus.devices] == [
        ("cmp_sensor", "sht31", 0x44)
    ]
    assert inputs.report_interval_ms == 10_000
    assert inputs.unsupported == (
        "cmp_rtc (I2C device type not given)",
        "cmp_display (I2C device type not given)",
    )
    assert inputs.read == {"cmp_firmware", "cmp_mcu", "cmp_sensor", "net_i2c"}


def test_command_names_come_from_component_names() -> None:
    assert command_name("Pan servo") == "pan"
    assert command_name("Servo") == "servo"
    assert command_name("Left gripper servo #2") == "left_gripper_2"
    assert command_name("Temperature and humidity sensor") == "temperature_and_humidity_sensor"


def test_the_servo_range_comes_from_the_command_range_not_the_requirement(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    requirement = r3.node("req_tilt_range")
    assert isinstance(requirement, Requirement)
    unbound = apply_update(r3, registry, requirement.model_copy(update={"subject": None})).version
    assert unbound is not None

    tilt = read(unbound).servos[1]

    assert (tilt.min_deg, tilt.max_deg, tilt.rest_deg) == (0, 90, 45)


def test_a_servo_input_without_a_command_range_is_a_finding(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    servo = r3.node("cmp_servo_tilt")
    assert isinstance(servo, Component)
    ports = tuple(
        p.model_copy(update={"properties": Parameters({
            k: v for k, v in p.properties.items() if k != "command_range"})})
        for p in servo.ports
    )  # fmt: skip
    without = r3.model_copy(
        update={
            "nodes": tuple(
                servo.model_copy(update={"ports": ports}) if n.id == servo.id else n
                for n in r3.nodes
            )
        }
    )

    findings = firmware_inputs(without, "cmp_firmware", TEMPLATES)

    assert isinstance(findings, list)
    assert [(f.code, f.node_ids, f.port_ids) for f in findings] == [
        ("firmware.input_missing", ("cmp_servo_tilt",), ("prt_servo_tilt_signal",))
    ]


@pytest.mark.parametrize(("low", "high"), [(200, 250), (-10, 170), (10, 190)])
def test_a_command_range_outside_the_servo_travel_is_an_error(
    r3: ProjectVersion, registry: PackRegistry, low: float, high: float
) -> None:
    version = set_pan_range(r3, registry, low, high).version
    assert version is not None  # requirement.unmet is a warning

    findings = firmware_inputs(version, "cmp_firmware", TEMPLATES)

    assert isinstance(findings, list)
    assert [(f.code, f.node_ids, f.port_ids) for f in findings] == [
        ("firmware.range_outside_travel", ("cmp_servo_pan",), ("prt_servo_pan_signal",))
    ]


def test_the_full_travel_is_allowed_and_a_single_angle_is_not(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    full = set_pan_range(r3, registry, 0, 180).version
    point = set_pan_range(r3, registry, 45, 45).version
    assert full is not None and point is not None

    assert (read(full).servos[0].min_deg, read(full).servos[0].max_deg) == (0, 180)
    assert read_findings(point) == ["firmware.servo_range_empty"]


def test_the_mcu_must_be_found(r3: ProjectVersion) -> None:
    edges = tuple(e for e in r3.edges if e.id != "edg_cmp_firmware__depends_on__cmp_mcu")

    assert read_findings(r3.model_copy(update={"edges": edges})) == ["firmware.mcu_not_found"]


def test_only_installed_platforms_are_built(r3: ProjectVersion, registry: PackRegistry) -> None:
    mcu = r3.node("cmp_mcu")
    assert isinstance(mcu, Component)
    avr = {**mcu.parameters, "firmware_platform": mcu.parameters["board"].model_copy(
        update={"value": "atmelavr"})}  # fmt: skip
    version = apply_update(r3, registry, mcu.model_copy(update={"parameters": avr})).version
    assert version is not None

    assert read_findings(version) == ["firmware.platform_not_installed", "firmware.no_template"]


def test_an_input_only_servo_pin_fails_before_any_job(
    r3: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    # The electronics pack rejects the change set ...
    rejected = move_wire(r3, registry, PAN_SIGNAL, "prt_mcu_gpio_34")
    assert [f.code for f in rejected.new_errors] == ["electronics.output_on_input_only_pin"]
    # ... and the generator, reading the same pin through port properties, refuses too.
    wire = r3.node(PAN_SIGNAL)
    assert wire is not None
    moved = wire.model_copy(update={"port_a": "prt_mcu_gpio_34"})
    lenient = r3.model_copy(
        update={"nodes": tuple(moved if n.id == PAN_SIGNAL else n for n in r3.nodes)}
    )
    runner = FakeJobRunner(fake_firmware)

    findings = generate(lenient, registry, store, runner)

    assert [(f.code, f.port_ids) for f in findings if isinstance(f, Finding)] == [
        ("firmware.pin_not_output", ("prt_mcu_gpio_34",))
    ]
    assert runner.specs == []


def test_a_template_needing_an_unlisted_library_fails_before_any_job(
    r3: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    servo = replace(SERVO_TEMPLATE, libraries=("ESP32Servo", "SomeMotorLib"))
    generator = make_generator({**TEMPLATES, SERVO: servo})
    registry.for_pack("test").generator("test.unlisted", generator)
    runner = FakeJobRunner(fake_firmware)

    findings = generate(r3, registry, store, runner, name="test.unlisted")

    assert isinstance(findings, list)
    assert [f.code for f in findings] == ["firmware.library_not_allowed"] * 2
    assert "SomeMotorLib" in findings[0].message
    assert runner.specs == []


# --- The generated project -------------------------------------------------------------


def test_r3_pins_and_limits_come_from_the_model(r3: ProjectVersion) -> None:
    project = files(r3)

    assert "#define PIN_PAN 18" in project["include/pins.h"]
    assert "#define PIN_TILT 19" in project["include/pins.h"]
    for line in (
        "#define LIMIT_PAN_MIN_DEG 0",
        "#define LIMIT_PAN_MAX_DEG 180",
        "#define LIMIT_PAN_REST_DEG 90",
        "#define LIMIT_TILT_MAX_DEG 90",
    ):
        assert line in project["include/vc_limits.h"]
    assert (
        "// cmp_servo_pan range from prt_servo_pan_signal.command_range"
        in (project["include/vc_limits.h"])
    )
    assert 'command_is(cmd, "pan")' in project["src/main.cpp"]
    assert "#include <ESP32Servo.h>" in project["src/main.cpp"]
    assert "platform = espressif32@9.0.0" in project["platformio.ini"]
    assert "board = esp32dev" in project["platformio.ini"]
    assert "lib_deps" not in project["platformio.ini"].split("no lib_deps")[1]


def test_r2_reads_its_sensor_on_the_modelled_bus(r2: ProjectVersion) -> None:
    project = files(r2)

    assert "#define PIN_I2C_SDA 21" in project["include/pins.h"]
    assert "#define PIN_I2C_SCL 22" in project["include/pins.h"]
    assert "#define I2C_TEMPERATURE_AND_HUMIDITY_SENSOR_ADDRESS 0x44" in project["include/pins.h"]
    assert "#define REPORT_INTERVAL_MS 10000UL" in project["include/vc_limits.h"]
    assert "Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);" in project["src/main.cpp"]
    assert "#include <Adafruit_SHT31.h>" in project["src/main.cpp"]
    assert "Servo" not in project["src/main.cpp"]


R2_PINS_H = """\
// Generated by VibeCreate from the project model. Regenerate instead of editing.
// MCU: cmp_mcu (esp32dev)
#pragma once

// I2C bus net_i2c
#define PIN_I2C_SDA 21
#define PIN_I2C_SCL 22
// cmp_sensor (sht31)
#define I2C_TEMPERATURE_AND_HUMIDITY_SENSOR_ADDRESS 0x44
"""
R3_PINS_H = """\
// Generated by VibeCreate from the project model. Regenerate instead of editing.
// MCU: cmp_mcu (esp32dev)
#pragma once

// cmp_servo_pan signal, wired by con_mcu_gpio_18__servo_pan_signal
#define PIN_PAN 18
// cmp_servo_tilt signal, wired by con_mcu_gpio_19__servo_tilt_signal
#define PIN_TILT 19
"""


def test_pins_h_is_unchanged_by_net_roles_and_command_ranges(
    r2: ProjectVersion, r3: ProjectVersion
) -> None:
    """Byte for byte the pins.h generated from the TASK-0005 model (net parameters)."""
    assert files(r2)["include/pins.h"] == R2_PINS_H
    assert files(r3)["include/pins.h"] == R3_PINS_H


def test_i2c_pins_follow_the_member_roles(r2: ProjectVersion, registry: PackRegistry) -> None:
    bus = net(r2, "net_i2c")
    swapped = bus.model_copy(
        update={
            "members": tuple(
                NetMember(port_id=m.port_id, role={"sda": "scl", "scl": "sda"}[m.role])
                if m.role in ("sda", "scl")
                else m
                for m in bus.members
            )
        }
    )
    version = apply_update(r2, registry, swapped).version
    assert version is not None

    pins = files(version)["include/pins.h"]

    assert "#define PIN_I2C_SDA 22" in pins and "#define PIN_I2C_SCL 21" in pins


def test_an_i2c_bus_without_an_scl_member_is_a_read_finding(r2: ProjectVersion) -> None:
    bus = net(r2, "net_i2c")
    no_scl = bus.model_copy(update={"members": tuple(m for m in bus.members if m.role != "scl")})
    lenient = r2.model_copy(
        update={"nodes": tuple(no_scl if n.id == bus.id else n for n in r2.nodes)}
    )

    assert read_findings(lenient) == ["firmware.i2c_pins_missing"]


STANDARD_HEADERS = frozenset(
    {
        # C library (and the <c...> C++ wrappers' names without the c)
        "assert.h", "complex.h", "ctype.h", "errno.h", "fenv.h", "float.h", "inttypes.h",
        "iso646.h", "limits.h", "locale.h", "math.h", "setjmp.h", "signal.h", "stdalign.h",
        "stdarg.h", "stdatomic.h", "stdbool.h", "stddef.h", "stdint.h", "stdio.h", "stdlib.h",
        "stdnoreturn.h", "string.h", "tgmath.h", "threads.h", "time.h", "uchar.h", "wchar.h",
        "wctype.h",
        # POSIX and newlib headers the toolchains ship
        "unistd.h", "fcntl.h", "sys/types.h", "sched.h", "pthread.h", "endian.h", "malloc.h",
        "alloca.h", "memory.h", "strings.h", "termios.h", "dirent.h", "regex.h", "config.h",
        # Arduino core and common libraries (ESP32 Arduino)
        "Arduino.h", "Wire.h", "SPI.h", "WString.h", "Print.h", "Stream.h", "Client.h",
        "Server.h", "IPAddress.h", "HardwareSerial.h", "Esp.h", "pins_arduino.h", "binary.h",
        "Servo.h", "ESP32Servo.h", "Adafruit_SHT31.h",
        # Unity test framework
        "unity.h", "unity_config.h",
    }
)  # fmt: skip
"""Headers a generated header must not shadow (a fixed list, see TASK-0006 5.4)."""


@pytest.mark.parametrize("product", ["r2", "r3"])
def test_generated_headers_shadow_no_toolchain_header(
    product: str, r2: ProjectVersion, r3: ProjectVersion
) -> None:
    project = files({"r2": r2, "r3": r3}[product])

    assert not [path for path, text in project.items() if "#include_next" in text]
    headers = {p.rsplit("/", 1)[-1].lower() for p in project if p.endswith(".h")}
    assert headers == {"pins.h", "vc_limits.h", "control.h"}
    assert not headers & {h.rsplit("/", 1)[-1].lower() for h in STANDARD_HEADERS}
    assert "include/limits.h" not in project


def test_no_pin_number_is_written_by_hand() -> None:
    """Pins and addresses appear only in generated headers, never in templates or code."""
    package = resources.files("vibecreate.packs.firmware")
    texts = {
        path.name: path.read_text()
        for folder in (package, package.joinpath("templates"))
        for path in folder.iterdir()
        if path.name.endswith((".py", ".tmpl", ".h", ".cpp"))
    }
    for name, text in texts.items():
        assert not re.search(r"\bPIN_\w+\s+\d|attach\(\d|begin\(0x|\bGPIO ?\d", text), name
        assert not re.search(r"cmp_|prt_|\br[123]\b|\bpan\b|\btilt\b", text), name


def test_the_source_archive_is_deterministic(r3: ProjectVersion) -> None:
    project = project_files(read(r3), TEMPLATES)

    first, second = source_archive(project), source_archive(dict(reversed(project.items())))

    assert first == second
    with tarfile.open(fileobj=io.BytesIO(first), mode="r:gz") as tar:
        members = tar.getmembers()
    names = [m.name for m in members if m.isfile()]
    assert names == sorted(names)
    assert {(m.mtime, m.uid, m.gid, m.uname) for m in members} == {(0, 0, 0, "")}
    assert first[4:8] == b"\0\0\0\0"  # gzip header mtime


# --- The generator with a fake job -----------------------------------------------------


def test_generates_four_artefacts_for_the_firmware_module(
    r3: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    runner = FakeJobRunner(fake_firmware)
    change_set = generate(r3, registry, store, runner)
    assert isinstance(change_set, ChangeSet)
    version = apply_change_set(r3, change_set, registry).version
    assert version is not None

    found = artefacts(version)
    [spec] = runner.specs
    assert spec.image == FIRMWARE_IMAGE
    assert set(spec.inputs) == {"firmware_job.py", "source.tar.gz"}
    assert (
        sources(spec)["firmware/include/pins.h"]
        == project_files(read(r3), TEMPLATES)["include/pins.h"]
    )
    assert set(found) == {
        "cmp_firmware/firmware.bin",
        "cmp_firmware/source.tar.gz",
        "cmp_firmware/build.log",
        "cmp_firmware/tests.json",
    }
    binary = found["cmp_firmware/firmware.bin"]
    assert str(binary.parameters["binary_size"].value) == "1025 B"
    assert found["cmp_firmware/tests.json"].parameters["tests_passed"].value == 8
    assert stale(version) == set()


def test_moving_the_pan_signal_changes_pins_h_and_the_artefacts(
    r3: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    before = generated(r3, registry, store)

    result = move_wire(before, registry, PAN_SIGNAL, "prt_mcu_gpio_25")
    assert result.version is not None and result.findings == ()
    moved = result.version

    assert "#define PIN_PAN 25" in files(moved)["include/pins.h"]
    # The host tests do not use pins, so their results stay fresh.
    assert stale(moved) == {
        "cmp_firmware/firmware.bin",
        "cmp_firmware/source.tar.gz",
        "cmp_firmware/build.log",
    }
    after = generated(moved, registry, store)
    assert stale(after) == set()
    for key in ("cmp_firmware/firmware.bin", "cmp_firmware/source.tar.gz"):
        assert sha(after, key) != sha(before, key), key


def test_moving_a_pin_leaves_the_test_results_fresh(
    r3: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    """The host tests never use pins.h, so their results are not made from the pins."""
    version = generated(r3, registry, store)
    results = artefacts(version)["cmp_firmware/tests.json"]
    made_from = {
        e.target for e in version.edges if e.source == results.id and e.type == "generated_from"
    }

    moved = move_wire(version, registry, PAN_SIGNAL, "prt_mcu_gpio_25").version
    assert moved is not None

    assert made_from == {"cmp_firmware", "cmp_servo_pan", "cmp_servo_tilt"}
    assert not is_artefact_stale(moved, results.id)
    assert is_artefact_stale(moved, artefacts(moved)["cmp_firmware/firmware.bin"].id)


def test_changing_the_pan_range_changes_limits_h_and_the_test(
    r3: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    before = generated(r3, registry, store)

    narrowed = set_pan_range(before, registry, 30, 150).version
    assert narrowed is not None

    project = files(narrowed)
    assert "#define LIMIT_PAN_MIN_DEG 30" in project["include/vc_limits.h"]
    assert "#define LIMIT_PAN_MAX_DEG 150" in project["include/vc_limits.h"]
    test = project["test/test_control/test_main.cpp"]
    assert 'parse_command("pan 180", &cmd)' in test
    assert "TEST_ASSERT_EQUAL_INT(150, control::clamp(cmd.value, LIMIT_PAN_MIN_DEG" in test
    assert "TEST_ASSERT_EQUAL_INT(30, control::clamp(0, LIMIT_PAN_MIN_DEG" in test
    assert "RUN_TEST(test_pan_is_clamped_to_30_150);" in test
    assert stale(narrowed) == {
        "cmp_firmware/firmware.bin",
        "cmp_firmware/source.tar.gz",
        "cmp_firmware/build.log",
        "cmp_firmware/tests.json",
    }


def test_changing_only_the_requirement_changes_no_generated_file(
    r3: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    before = generated(r3, registry, store)

    result = set_pan_requirement(before, registry, 30, 150)
    assert result.version is not None

    assert [(f.severity, f.code, f.port_ids) for f in result.findings] == [
        ("warning", "requirement.unmet", ("prt_servo_pan_signal",))
    ]
    assert stale(result.version) == set()
    after = generated(result.version, registry, store)
    key = "cmp_firmware/source.tar.gz"
    assert sha(after, key) == sha(before, key)
    assert files(result.version) == files(before)


def test_generating_twice_gives_the_same_source_archive(
    r3: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    first, second = generate(r3, registry, store), generate(r3, registry, store)
    assert isinstance(first, ChangeSet) and isinstance(second, ChangeSet)

    def archive_sha(change_set: ChangeSet) -> object:
        version = apply_change_set(r3, change_set, registry).version
        assert version is not None
        return sha(version, "cmp_firmware/source.tar.gz")

    assert archive_sha(first) == archive_sha(second)


@pytest.mark.parametrize(
    ("handler", "code", "in_message"),
    [
        (broken_build, "firmware.build_failed", "error: 'oops' does not name a type"),
        (failing_tests, "firmware.tests_failed", "test_x:FAIL"),
        (tampered_archive, "firmware.source_mismatch", "not the one it was given"),
    ],
)
def test_job_results_that_failed_are_findings(
    r3: ProjectVersion,
    registry: PackRegistry,
    store: LocalArtefactStore,
    handler: object,
    code: str,
    in_message: str,
) -> None:
    assert callable(handler)
    findings = generate(r3, registry, store, FakeJobRunner(handler))

    assert isinstance(findings, list)
    assert [(f.code, f.node_ids) for f in findings] == [(code, ("cmp_firmware",))]
    assert in_message in findings[0].message
    assert list(store.root.glob("*")) == []


def test_a_build_failure_quotes_the_build_not_the_tests() -> None:
    log = "$ pio run -e esp32\nmain.cpp:1: error: boom\n$ pio test -e native\nx [ERRORED]\n"

    build, tests = log_sections(log)

    assert excerpt(build) == "main.cpp:1: error: boom"
    assert excerpt(tests) == "x [ERRORED]"


def test_excerpt_prefers_error_lines() -> None:
    log = "\n".join([*(f"line {i}" for i in range(100)), "main.cpp:3: error: boom", "done"])

    assert excerpt(log) == "main.cpp:3: error: boom"
    assert excerpt("a\nb\nc", lines=2) == "b\nc"
