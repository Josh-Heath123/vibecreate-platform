"""The electronics pack: board files, GPIO ports, pin rules and the I2C bus validator."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fixtures import fixture_pack
from fixtures.builders import connection, params, port
from fixtures.wiring import PAN_SIGNAL, apply_update, move_wire, net
from vibecreate.core.model.nodes import Component, NetMember, Parameter
from vibecreate.core.model.project import ProjectVersion, validate
from vibecreate.core.packs.registry import PackRegistry
from vibecreate.packs import electronics, fdm, firmware, mechanical
from vibecreate.packs.electronics import DEFAULT_BOARD, gpio_ports, load_boards, mcu_board


def codes(findings: object) -> list[str]:
    assert isinstance(findings, tuple | list)
    return [f.code for f in findings]


# --- Board files -----------------------------------------------------------------------


def test_the_bundled_esp32_board() -> None:
    board = load_boards()[DEFAULT_BOARD]

    assert board.firmware.platform == "espressif32"
    assert board.firmware.board == "esp32dev"
    assert [g.gpio for g in board.gpios if g.input_only] == [34, 35, 36, 39]
    assert [g.gpio for g in board.gpios if g.strapping] == [0, 2, 5, 12, 15]
    assert all(not g.pwm and not g.digital_out for g in board.gpios if g.input_only)
    # UART0 and the flash pins are not offered at all.
    assert {1, 3, *range(6, 12)}.isdisjoint(g.gpio for g in board.gpios)


def test_gpio_ports_carry_the_capabilities_as_properties() -> None:
    ports = {p.id: p for p in gpio_ports(load_boards()[DEFAULT_BOARD], "prt_x")}
    pin = ports["prt_x_gpio_34"]

    assert pin.port_type == "electrical.gpio"
    assert {k: v.value for k, v in pin.properties.items() if k != "logic_level"} == {
        "gpio": 34,
        "digital_out": False,
        "pwm": False,
        "adc": True,
        "input_only": True,
        "strapping": False,
    }
    assert str(pin.properties["logic_level"].value) == "3.3 V"


def test_a_second_board_is_a_new_file(tmp_path: Path) -> None:
    (tmp_path / "tiny.json").write_text(
        json.dumps(
            {
                "id": "tiny",
                "name": "Tiny board",
                "logic_level_v": 5.0,
                "firmware": {"platform": "atmelavr", "board": "uno", "framework": "arduino"},
                "gpios": [
                    {
                        "gpio": 9,
                        "digital_out": True,
                        "pwm": True,
                        "adc": False,
                        "input_only": False,
                        "strapping": False,
                    }
                ],
            }
        )
    )

    boards = load_boards(tmp_path)
    mcu = mcu_board("cmp_uno", "Uno", boards["tiny"])

    assert set(boards) == {DEFAULT_BOARD, "tiny"}
    assert [p.id for p in mcu.ports] == ["prt_uno_gpio_9"]
    assert mcu.parameters["firmware_platform"].value == "atmelavr"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{}", "invalid board file"),
        ('{"id": "other", "name": "x", "logic_level_v": 3.3, '
         '"firmware": {"platform": "p", "board": "b", "framework": "f"}, "gpios": []}',
         "!= file name"),
    ],
)  # fmt: skip
def test_invalid_board_files_are_rejected(tmp_path: Path, content: str, message: str) -> None:
    (tmp_path / "bad.json").write_text(content)

    with pytest.raises(ValueError, match=message):
        load_boards(tmp_path)


# --- Pin rules (R3: servo signals on GPIO 18 and 19) -----------------------------------


def test_a_servo_signal_on_an_input_only_pin_is_rejected(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    result = move_wire(r3, registry, PAN_SIGNAL, "prt_mcu_gpio_34")

    assert result.version is None
    assert [(f.code, f.node_ids, f.port_ids) for f in result.new_errors] == [
        (
            "electronics.output_on_input_only_pin",
            (PAN_SIGNAL, "cmp_mcu", "cmp_servo_pan"),
            ("prt_mcu_gpio_34", "prt_servo_pan_signal"),
        )
    ]


def test_a_digital_input_on_an_input_only_pin_is_rejected(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    servo = r3.node("cmp_servo_pan")
    assert isinstance(servo, Component)
    led = servo.model_copy(
        update={"ports": (*servo.ports, port("prt_servo_pan_enable", "electrical.digital_input"))}
    )
    version = apply_update(r3, registry, led).version
    assert version is not None
    wire = connection("prt_mcu_gpio_35", "prt_servo_pan_enable", "electrical.wire")

    findings = validate(version.model_copy(update={"nodes": (*version.nodes, wire)}), registry)

    assert codes(findings) == ["electronics.output_on_input_only_pin"]


def test_a_pin_without_pwm_cannot_drive_a_pwm_input(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    mcu = r3.node("cmp_mcu")
    assert isinstance(mcu, Component)
    no_pwm = tuple(
        p.model_copy(update={"properties": {**p.properties, "pwm": Parameter(value=False)}})
        if p.id == "prt_mcu_gpio_18"
        else p
        for p in mcu.ports
    )
    unboarded = mcu.model_copy(update={"ports": no_pwm, "parameters": params()})

    result = apply_update(r3, registry, unboarded)

    assert codes(result.new_errors) == ["electronics.pin_lacks_capability"]


def test_a_strapping_pin_warns_but_does_not_block(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    result = move_wire(r3, registry, PAN_SIGNAL, "prt_mcu_gpio_15")

    assert result.version is not None
    assert [(f.code, f.severity, f.port_ids) for f in result.findings] == [
        ("electronics.strapping_pin", "warning", ("prt_mcu_gpio_15",))
    ]


def test_the_mcu_ports_must_match_its_board(r3: ProjectVersion, registry: PackRegistry) -> None:
    mcu = r3.node("cmp_mcu")
    assert isinstance(mcu, Component)
    claims_pwm = tuple(
        p.model_copy(update={"properties": {**p.properties, "pwm": Parameter(value=True)}})
        if p.id == "prt_mcu_gpio_34"
        else p
        for p in mcu.ports
    )
    renumbered = tuple(
        p.model_copy(update={"properties": {**p.properties, "gpio": Parameter(value=7)}})
        if p.id == "prt_mcu_gpio_33"
        else p
        for p in claims_pwm
    )

    findings = apply_update(r3, registry, mcu.model_copy(update={"ports": renumbered})).new_errors
    unknown = apply_update(
        r3, registry, mcu.model_copy(update={"parameters": params(board="no_such_board")})
    ).new_errors

    assert [(f.code, f.port_ids) for f in findings] == [
        ("electronics.gpio_not_on_board", ("prt_mcu_gpio_33",)),
        ("electronics.gpio_mismatch", ("prt_mcu_gpio_34",)),
    ]
    assert codes(unknown) == ["electronics.unknown_board"]


def test_boards_are_configurable(tmp_path: Path, r3: ProjectVersion) -> None:
    registry = PackRegistry(strict=True)
    mechanical.register(registry.for_pack(mechanical.PACK))
    fdm.register(registry.for_pack(fdm.PACK))
    electronics.register(
        registry.for_pack(electronics.PACK), boards=load_boards(tmp_path, include_bundled=False)
    )
    firmware.register(registry.for_pack(firmware.PACK))
    fixture_pack.register(registry)

    assert codes(validate(r3, registry)) == ["electronics.unknown_board"]


# --- I2C bus (R2: SDA on GPIO 21, SCL on GPIO 22) --------------------------------------


def test_r2_bus_has_sda_and_scl(r2: ProjectVersion) -> None:
    bus = net(r2, "net_i2c")

    assert {k: v.value for k, v in bus.parameters.items()} == {
        "sda": "prt_mcu_gpio_21",
        "scl": "prt_mcu_gpio_22",
    }


def test_i2c_bus_needs_sda_and_scl(r2: ProjectVersion, registry: PackRegistry) -> None:
    bus = net(r2, "net_i2c")
    no_scl = bus.model_copy(update={"parameters": params(sda="prt_mcu_gpio_21")})
    not_a_member = bus.model_copy(
        update={"parameters": params(sda="prt_mcu_gpio_21", scl="prt_mcu_gpio_23")}
    )

    assert codes(apply_update(r2, registry, no_scl).new_errors) == ["electronics.i2c_pins_missing"]
    assert codes(apply_update(r2, registry, not_a_member).new_errors) == [
        "electronics.i2c_pins_missing"
    ]


def test_i2c_lines_need_output_capable_pins(r2: ProjectVersion, registry: PackRegistry) -> None:
    bus = net(r2, "net_i2c")
    members = tuple(
        NetMember(port_id="prt_mcu_gpio_34") if m.port_id == "prt_mcu_gpio_22" else m
        for m in bus.members
    )
    on_input_only = bus.model_copy(
        update={
            "members": members,
            "parameters": params(sda="prt_mcu_gpio_21", scl="prt_mcu_gpio_34"),
        }
    )

    findings = apply_update(r2, registry, on_input_only).new_errors

    assert [(f.code, f.node_ids, f.port_ids) for f in findings] == [
        ("electronics.i2c_pin_not_capable", ("net_i2c", "cmp_mcu"), ("prt_mcu_gpio_34",))
    ]


def test_i2c_bus_rejects_other_gpio_members(r2: ProjectVersion, registry: PackRegistry) -> None:
    bus = net(r2, "net_i2c")
    extra = bus.model_copy(update={"members": (*bus.members, NetMember(port_id="prt_mcu_gpio_23"))})
    same = bus.model_copy(
        update={"parameters": params(sda="prt_mcu_gpio_21", scl="prt_mcu_gpio_21")}
    )

    assert codes(apply_update(r2, registry, extra).new_errors) == ["electronics.i2c_unexpected_pin"]
    assert "electronics.i2c_pins_missing" in codes(apply_update(r2, registry, same).new_errors)
