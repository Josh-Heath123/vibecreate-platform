"""R3: a two-axis pan-tilt mechanism controlled from a browser.

Built from an empty project through change sets only. Mechanical chain: base holds the
pan servo; the pan servo's horn turns the pan bracket; the pan bracket holds the tilt
servo; the tilt servo's horn turns the tilt bracket (which carries the payload).
"""

from __future__ import annotations

from fixtures.builders import add_edges, add_nodes, apply_all, connection, edge, params, port, q
from vibecreate.core.model.changes import ChangeSet, UpdateNode
from vibecreate.core.model.nodes import (
    Component,
    Decision,
    Function,
    Instruction,
    Issue,
    Node,
    Process,
    QuantityRange,
    RangeTarget,
    Requirement,
    Subject,
    Subsystem,
    Test,
    ValueTarget,
)
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.registry import PackRegistry
from vibecreate.packs.electronics import DEFAULT_BOARD, load_boards, mcu_board

PROJECT_ID = "r3_pan_tilt"
AXES = ("pan", "tilt")


RANGES = (
    Requirement(
        id="req_pan_range",
        name="Pan range",
        text="Pan through 180 degrees: commanded angles from 0 to 180 degrees.",
        target=RangeTarget(min=q(0, "degree"), max=q(180, "degree")),
    ),
    Requirement(
        id="req_tilt_range",
        name="Tilt range",
        text="Tilt through 90 degrees: commanded angles from 0 to 90 degrees.",
        target=RangeTarget(min=q(0, "degree"), max=q(90, "degree")),
    ),
)
"""Each range's subject (set once the servos exist) is the ``command_range`` of its
servo's signal input: the angles the design commands it across (ADR-0011)."""


def _requirements_and_functions() -> ChangeSet:
    nodes: list[Node] = [
        *RANGES,
        Requirement(
            id="req_payload",
            name="Payload",
            text="Carry a 150 g payload.",
            target=ValueTarget(value=q(150, "g"), comparison="ge"),
        ),
        Requirement(
            id="req_move_time",
            name="Move time",
            text="Complete a full-range move in at most 1 s.",
            target=ValueTarget(value=q(1, "s"), comparison="le"),
        ),
        Function(id="fn_pan", name="Pan", description="Rotate the payload about a vertical axis"),
        Function(
            id="fn_tilt", name="Tilt", description="Rotate the payload about a horizontal axis"
        ),
        Function(id="fn_control", name="Control from browser"),
        Subsystem(id="sub_pan_axis", name="Pan axis"),
        Subsystem(id="sub_tilt_axis", name="Tilt axis"),
        Subsystem(id="sub_control", name="Control"),
    ]
    edges = [
        edge("satisfies", "fn_pan", "req_pan_range"),
        edge("satisfies", "fn_tilt", "req_tilt_range"),
        edge("realises", "sub_pan_axis", "fn_pan"),
        edge("realises", "sub_tilt_axis", "fn_tilt"),
        edge("realises", "sub_control", "fn_control"),
    ]
    return ChangeSet(
        id="cs_r3_requirements",
        author="user",
        summary="Requirements, functions and subsystems",
        operations=add_nodes(nodes, "captured from the user's description")
        + add_edges(edges, "function decomposition"),
    )


COMMAND_RANGES = {"pan": (0, 180), "tilt": (0, 90)}
"""Each servo's commanded range in degrees: what the firmware clamps to."""


def command_range(axis: str) -> QuantityRange:
    """The commanded range of the servo on ``axis``."""
    low, high = COMMAND_RANGES[axis]
    return QuantityRange(min=q(low, "degree"), max=q(high, "degree"))


def _servo(axis: str) -> Component:
    return Component(
        id=f"cmp_servo_{axis}",
        name=f"{axis.capitalize()} servo",
        kind="purchased_part.servo",
        parameters=params(stall_torque=q(0.25, "N*m")),
        ports=[
            port(f"prt_servo_{axis}_horn", "mechanical.servo_spline", teeth=25),
            port(f"prt_servo_{axis}_body", "mechanical.servo_body", size="micro"),
            port(
                f"prt_servo_{axis}_signal",
                "electrical.pwm_input",
                five_volt_only=False,
                protocol="servo",
                command_range=command_range(axis),
            ),
            port(
                f"prt_servo_{axis}_power",
                "electrical.power_input",
                min_voltage=q(4.8, "V"),
                max_voltage=q(6, "V"),
            ),
            port(f"prt_servo_{axis}_gnd", "electrical.ground"),
        ],
    )


def _components() -> ChangeSet:
    printed = params(material="PETG")
    nodes: list[Node] = [
        _servo("pan"),
        _servo("tilt"),
        Component(
            id="cmp_base",
            name="Printed base",
            kind="mechanical.printed_part",
            parameters=printed,
            ports=[port("prt_base_pan_pocket", "mechanical.servo_pocket", size="micro")],
        ),
        Component(
            id="cmp_pan_bracket",
            name="Printed pan bracket",
            kind="mechanical.printed_part",
            parameters=printed,
            ports=[
                port("prt_pan_bracket_horn_mount", "mechanical.horn_mount", teeth=25),
                port("prt_pan_bracket_tilt_pocket", "mechanical.servo_pocket", size="micro"),
            ],
        ),
        Component(
            id="cmp_tilt_bracket",
            name="Printed tilt bracket",
            kind="mechanical.printed_part",
            parameters=printed,
            ports=[port("prt_tilt_bracket_horn_mount", "mechanical.horn_mount", teeth=25)],
        ),
        mcu_board(
            "cmp_mcu",
            "MCU board",
            load_boards()[DEFAULT_BOARD],
            extra_ports=[
                port(
                    "prt_mcu_5v_in",
                    "electrical.power_input",
                    min_voltage=q(4.5, "V"),
                    max_voltage=q(5.5, "V"),
                ),
                port("prt_mcu_gnd", "electrical.ground"),
            ],
        ),
        Component(
            id="cmp_supply",
            name="5 V supply",
            kind="electronics.power_supply",
            ports=[
                port(
                    "prt_supply_5v",
                    "electrical.power_output",
                    voltage=q(5, "V"),
                    max_current=q(3, "A"),
                ),
                port("prt_supply_gnd", "electrical.ground"),
            ],
        ),
        Component(
            id="cmp_firmware",
            name="Firmware",
            kind="firmware.module",
            ports=[port("prt_firmware_api", "data.http_server")],
        ),
        Component(
            id="cmp_web_app",
            name="Web app",
            kind="web_app",
            ports=[port("prt_web_app_api", "data.http_client")],
        ),
    ]
    edges = [
        *(edge("part_of", f"cmp_servo_{axis}", f"sub_{axis}_axis") for axis in AXES),
        edge("part_of", "cmp_base", "sub_pan_axis"),
        edge("part_of", "cmp_pan_bracket", "sub_pan_axis"),
        edge("part_of", "cmp_tilt_bracket", "sub_tilt_axis"),
        *(edge("part_of", c, "sub_control") for c in ("cmp_mcu", "cmp_firmware", "cmp_web_app")),
        *(edge("realises", f"cmp_servo_{axis}", f"fn_{axis}") for axis in AXES),
        *(edge("satisfies", f"cmp_servo_{axis}", "req_payload") for axis in AXES),
        *(edge("satisfies", f"cmp_servo_{axis}", "req_move_time") for axis in AXES),
        edge("realises", "cmp_firmware", "fn_control"),
        edge("realises", "cmp_web_app", "fn_control"),
        edge("depends_on", "cmp_firmware", "cmp_mcu"),
        *(edge("depends_on", "cmp_firmware", f"cmp_servo_{axis}") for axis in AXES),
    ]
    return ChangeSet(
        id="cs_r3_components",
        author="ai",
        summary="Servos, printed parts, electronics and software",
        operations=add_nodes(nodes, "chosen to realise the functions")
        + add_edges(edges, "structure and dependencies")
        + [
            UpdateNode(
                node=r.model_copy(
                    update={
                        "subject": Subject(
                            node_id=f"cmp_servo_{axis}",
                            port_id=f"prt_servo_{axis}_signal",
                            property="command_range",
                        )
                    }
                ),
                reason="the servo now exists; its commanded angles must stay in this range",
            )
            for r, axis in zip(RANGES, AXES, strict=True)
        ],
    )


def _connections() -> ChangeSet:
    nodes = [
        connection("prt_base_pan_pocket", "prt_servo_pan_body", "mechanical.pocket_fit"),
        connection("prt_servo_pan_horn", "prt_pan_bracket_horn_mount", "mechanical.spline"),
        connection("prt_pan_bracket_tilt_pocket", "prt_servo_tilt_body", "mechanical.pocket_fit"),
        connection("prt_servo_tilt_horn", "prt_tilt_bracket_horn_mount", "mechanical.spline"),
        connection("prt_mcu_gpio_18", "prt_servo_pan_signal", "electrical.wire"),
        connection("prt_mcu_gpio_19", "prt_servo_tilt_signal", "electrical.wire"),
        *(
            connection("prt_supply_5v", f"prt_servo_{axis}_power", "electrical.wire")
            for axis in AXES
        ),
        *(
            connection("prt_supply_gnd", f"prt_servo_{axis}_gnd", "electrical.wire")
            for axis in AXES
        ),
        connection("prt_supply_5v", "prt_mcu_5v_in", "electrical.wire"),
        connection("prt_supply_gnd", "prt_mcu_gnd", "electrical.wire"),
        connection("prt_firmware_api", "prt_web_app_api", "data.http"),
    ]
    return ChangeSet(
        id="cs_r3_connections",
        author="ai",
        summary="Mechanical, electrical and data connections",
        operations=add_nodes(nodes, "how the parts fit and are wired together"),
    )


def _processes_decisions_and_guide() -> ChangeSet:
    printed_parts = ("base", "pan_bracket", "tilt_bracket")
    nodes: list[Node] = [
        *(
            Process(
                id=f"prc_print_{part}",
                name=f"Print {part.replace('_', ' ')}",
                kind="fdm.print",
                parameters=params(
                    layer_height=q(0.2, "mm"), printer_profile="generic_bedslinger_220"
                ),
            )
            for part in printed_parts
        ),
        Decision(
            id="dec_servos",
            name="Servos over steppers",
            choice="Hobby servos for both axes",
            rationale="Ranges of 180 and 90 degrees fit a servo; no homing or driver needed.",
            alternatives=["Stepper motors with drivers", "DC gear motors with encoders"],
        ),
        Issue(
            id="iss_torque_margin",
            name="Servo torque margin unverified",
            text="Stall torque has not been checked against the payload's moment.",
            severity="medium",
        ),
        Instruction(id="ins_r3_print", name="Print", order=1, text="Print the three parts."),
        Instruction(
            id="ins_r3_pan",
            name="Assemble pan axis",
            order=2,
            text="Press the pan servo into the base and fit the pan bracket to its horn.",
        ),
        Instruction(
            id="ins_r3_tilt",
            name="Assemble tilt axis",
            order=3,
            text="Press the tilt servo into the pan bracket and fit the tilt bracket to its horn.",
        ),
        Instruction(
            id="ins_r3_wire",
            name="Wire",
            order=4,
            text="Wire the servo signals to GPIO 18 and 19 and the servo power to the supply.",
        ),
        Test(id="tst_pan_sweep", name="Pan sweep", text="Sweep the pan axis end to end in 1 s."),
        Test(id="tst_tilt_sweep", name="Tilt sweep", text="Sweep the tilt axis end to end in 1 s."),
    ]
    edges = [
        *(edge("produces", f"prc_print_{part}", f"cmp_{part}") for part in printed_parts),
        *(edge("references", "dec_servos", f"cmp_servo_{axis}") for axis in AXES),
        *(edge("references", "iss_torque_margin", f"cmp_servo_{axis}") for axis in AXES),
        edge("references", "iss_torque_margin", "req_payload"),
        *(edge("references", "ins_r3_print", f"prc_print_{part}") for part in printed_parts),
        edge("references", "ins_r3_pan", "cmp_servo_pan"),
        edge("references", "ins_r3_pan", "cmp_base"),
        edge("references", "ins_r3_pan", "cmp_pan_bracket"),
        edge("references", "ins_r3_tilt", "cmp_servo_tilt"),
        edge("references", "ins_r3_tilt", "cmp_pan_bracket"),
        edge("references", "ins_r3_tilt", "cmp_tilt_bracket"),
        edge("references", "ins_r3_wire", "cmp_mcu"),
        edge("references", "ins_r3_wire", "cmp_supply"),
        *(edge("references", "ins_r3_wire", f"cmp_servo_{axis}") for axis in AXES),
        *(edge("verifies", f"tst_{axis}_sweep", f"req_{axis}_range") for axis in AXES),
        *(edge("verifies", f"tst_{axis}_sweep", "req_move_time") for axis in AXES),
        *(edge("references", f"tst_{axis}_sweep", f"cmp_servo_{axis}") for axis in AXES),
    ]
    return ChangeSet(
        id="cs_r3_guide",
        author="pack",
        summary="Print processes, decision, open issue, build guide and tests",
        operations=add_nodes(nodes, "record how to make, assemble and check it")
        + add_edges(edges, "link to what they are about"),
    )


CHANGE_SETS = (
    _requirements_and_functions,
    _components,
    _connections,
    _processes_decisions_and_guide,
)


def change_sets() -> list[ChangeSet]:
    """Return R3's change sets, in the order they are applied."""
    return [make() for make in CHANGE_SETS]


def build_r3(registry: PackRegistry) -> ProjectVersion:
    """Build R3 from an empty project and return the final version."""
    return apply_all(PROJECT_ID, change_sets(), registry)[-1]
