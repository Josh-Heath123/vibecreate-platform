"""R2: a USB-powered temperature and humidity data logger with a web dashboard.

Built from an empty project through change sets only. The sensor, RTC and display share
one I2C bus (a Net whose members have roles: GPIO 21 is ``sda``, GPIO 22 ``scl`` and
each device a ``target``; addresses are port properties); the SD card is
on SPI. A USB 5 V
supply feeds a 3.3 V regulator, and both rails are Nets, as is ground.
"""

from __future__ import annotations

from fixtures.builders import (
    add_edges,
    add_nodes,
    apply_all,
    connection,
    edge,
    net,
    params,
    port,
    q,
)
from vibecreate.core.model.changes import ChangeSet, UpdateNode
from vibecreate.core.model.nodes import (
    Component,
    Function,
    Instruction,
    NetMember,
    Node,
    Port,
    Process,
    RangeTarget,
    Requirement,
    Subject,
    Test,
    ValueTarget,
)
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.registry import PackRegistry
from vibecreate.packs.electronics import DEFAULT_BOARD, load_boards, mcu_board

PROJECT_ID = "r2_data_logger"
I2C_DEVICES = ("sensor", "rtc", "display")
I2C_PINS = {"sda": "prt_mcu_gpio_21", "scl": "prt_mcu_gpio_22"}
RAIL_3V3_LOADS = ("mcu", "sensor", "rtc", "display", "sd_card")
GROUNDED = ("usb_supply", "regulator", *RAIL_3V3_LOADS)


REQUIREMENTS = (
    Requirement(
        id="req_log_interval",
        name="Logging interval",
        text="Log temperature and humidity at least once a minute.",
        target=ValueTarget(value=q(60, "s"), comparison="le"),
    ),
    Requirement(
        id="req_usb_power",
        name="Battery-free USB power",
        text="Runs from a USB 5 V supply without a battery.",
        target=RangeTarget(min=q(4.75, "V"), max=q(5.25, "V")),
    ),
    Requirement(
        id="req_fits_printer",
        name="Enclosure fits printer",
        text="Each enclosure part fits a 220 mm cube build volume.",
        target=ValueTarget(value=q(220, "mm"), comparison="le"),
    ),
)
SUBJECTS = {
    "req_log_interval": Subject(node_id="cmp_firmware", parameter="log_interval"),
    "req_usb_power": Subject(
        node_id="cmp_usb_supply", port_id="prt_usb_supply_5v", property="voltage"
    ),
    "req_fits_printer": Subject(node_id="cmp_enclosure_base", parameter="max_extent"),
}
"""Set once the components exist: a subject must name an existing node."""


def _requirements_and_functions() -> ChangeSet:
    nodes: list[Node] = [
        *REQUIREMENTS,
        Function(id="fn_measure", name="Measure temperature and humidity"),
        Function(id="fn_log", name="Log readings with timestamps"),
        Function(id="fn_show", name="Show the latest reading"),
        Function(id="fn_view_remote", name="View readings in a browser"),
    ]
    return ChangeSet(
        id="cs_r2_requirements",
        author="user",
        summary="Requirements and functions",
        operations=add_nodes(nodes, "captured from the user's description"),
    )


def _supply_input(name: str, low: float, high: float, draw_ma: float) -> Port:
    return port(
        f"prt_{name}_vdd",
        "electrical.power_input",
        min_voltage=q(low, "V"),
        max_voltage=q(high, "V"),
        current_draw=q(draw_ma, "mA"),
    )


def _ground(name: str) -> Port:
    return port(f"prt_{name}_gnd", "electrical.ground")


def _i2c(name: str, address: int, **device: str) -> Port:
    return port(f"prt_{name}_i2c", "electrical.i2c_target", address=address, **device)


def _electronics() -> list[Node]:
    return [
        mcu_board(
            "cmp_mcu",
            "MCU board",
            load_boards()[DEFAULT_BOARD],
            extra_ports=(
                port("prt_mcu_spi", "electrical.spi_controller"),
                _supply_input("mcu", 3.0, 3.6, 80),
                _ground("mcu"),
            ),
        ),
        Component(
            id="cmp_sensor",
            name="Temperature and humidity sensor",
            kind="purchased_part.sensor",
            ports=(
                _i2c("sensor", 0x44, device="sht31"),
                _supply_input("sensor", 2.4, 3.6, 2),
                _ground("sensor"),
            ),
        ),
        Component(
            id="cmp_rtc",
            name="Real-time clock",
            kind="purchased_part.rtc",
            ports=(_i2c("rtc", 0x68), _supply_input("rtc", 2.0, 5.5, 1), _ground("rtc")),
        ),
        Component(
            id="cmp_display",
            name="Small OLED display",
            kind="purchased_part.display",
            ports=(
                _i2c("display", 0x3C),
                _supply_input("display", 3.0, 5.5, 20),
                _ground("display"),
                port(
                    "prt_display_bezel",
                    "mechanical.panel_mount",
                    width=q(26, "mm"),
                    height=q(14, "mm"),
                ),
            ),
        ),
        Component(
            id="cmp_sd_card",
            name="SD card module",
            kind="purchased_part.sd_card",
            ports=(
                port("prt_sd_card_spi", "electrical.spi_target"),
                _supply_input("sd_card", 2.7, 3.6, 100),
                _ground("sd_card"),
            ),
        ),
        Component(
            id="cmp_usb_supply",
            name="USB 5 V supply",
            kind="electronics.power_supply",
            ports=(
                port(
                    "prt_usb_supply_5v",
                    "electrical.power_output",
                    voltage=q(5, "V"),
                    max_current=q(500, "mA"),
                ),
                _ground("usb_supply"),
            ),
        ),
        Component(
            id="cmp_regulator",
            name="3.3 V regulator",
            kind="electronics.regulator",
            ports=(
                port(
                    "prt_regulator_vin",
                    "electrical.power_input",
                    min_voltage=q(4.5, "V"),
                    max_voltage=q(6, "V"),
                    current_draw=q(250, "mA"),
                ),
                port(
                    "prt_regulator_3v3",
                    "electrical.power_output",
                    voltage=q(3.3, "V"),
                    max_current=q(300, "mA"),
                ),
                _ground("regulator"),
            ),
        ),
    ]


def _components() -> ChangeSet:
    nodes: list[Node] = [
        *_electronics(),
        Component(
            id="cmp_firmware",
            name="Logger firmware",
            kind="firmware.module",
            parameters=params(log_interval=q(10, "s")),
            ports=(port("prt_firmware_api", "data.http_server"),),
        ),
        Component(
            id="cmp_dashboard",
            name="Web dashboard",
            kind="web_app",
            ports=(port("prt_dashboard_api", "data.http_client"),),
        ),
        Component(
            id="cmp_enclosure_base",
            name="Printed enclosure base",
            kind="mechanical.printed_part",
            parameters=params(material="PETG", max_extent=q(90, "mm")),
            ports=(port("prt_enclosure_base_rim", "mechanical.lid_joint"),),
        ),
        Component(
            id="cmp_enclosure_lid",
            name="Printed enclosure lid",
            kind="mechanical.printed_part",
            parameters=params(material="PETG", max_extent=q(90, "mm")),
            ports=(
                port(
                    "prt_enclosure_lid_window",
                    "mechanical.panel_cutout",
                    width=q(27, "mm"),
                    height=q(15, "mm"),
                ),
                port("prt_enclosure_lid_rim", "mechanical.lid_joint"),
            ),
        ),
    ]
    edges = [
        edge("realises", "cmp_sensor", "fn_measure"),
        edge("realises", "cmp_firmware", "fn_log"),
        edge("realises", "cmp_sd_card", "fn_log"),
        edge("realises", "cmp_display", "fn_show"),
        edge("realises", "cmp_dashboard", "fn_view_remote"),
        edge("satisfies", "cmp_firmware", "req_log_interval"),
        edge("satisfies", "cmp_usb_supply", "req_usb_power"),
        edge("satisfies", "cmp_enclosure_base", "req_fits_printer"),
        edge("satisfies", "cmp_enclosure_lid", "req_fits_printer"),
        *(
            edge("depends_on", "cmp_firmware", f"cmp_{device}")
            for device in ("mcu", *I2C_DEVICES, "sd_card")
        ),
    ]
    return ChangeSet(
        id="cs_r2_components",
        author="ai",
        summary="Electronics, software and enclosure",
        operations=add_nodes(nodes, "chosen to realise the functions")
        + add_edges(edges, "what they realise, satisfy and depend on")
        + [
            UpdateNode(
                node=r.model_copy(update={"subject": SUBJECTS[r.id]}),
                reason="the component now exists to evaluate it against",
            )
            for r in REQUIREMENTS
        ],
    )


def _links() -> ChangeSet:
    nodes: list[Node] = [
        net(
            "net_i2c",
            "electrical.i2c_bus",
            *(NetMember(port_id=p, role=role) for role, p in I2C_PINS.items()),
            *(NetMember(port_id=f"prt_{d}_i2c", role="target") for d in I2C_DEVICES),
            name="I2C bus",
        ),
        net(
            "net_5v",
            "electrical.power_rail",
            "prt_usb_supply_5v",
            "prt_regulator_vin",
            name="5 V rail",
        ),
        net(
            "net_3v3",
            "electrical.power_rail",
            "prt_regulator_3v3",
            *(f"prt_{load}_vdd" for load in RAIL_3V3_LOADS),
            name="3.3 V rail",
        ),
        net("net_gnd", "electrical.ground_net", *(f"prt_{c}_gnd" for c in GROUNDED), name="GND"),
        connection("prt_mcu_spi", "prt_sd_card_spi", "electrical.wire", "SPI to SD card"),
        connection("prt_firmware_api", "prt_dashboard_api", "data.http"),
        connection("prt_display_bezel", "prt_enclosure_lid_window", "mechanical.panel_mount"),
        connection("prt_enclosure_lid_rim", "prt_enclosure_base_rim", "mechanical.snap_fit"),
    ]
    return ChangeSet(
        id="cs_r2_links",
        author="ai",
        summary="Bus, power rails, SPI, data link and enclosure fit",
        operations=add_nodes(nodes, "how the parts are wired and fit together"),
    )


def _processes_and_guide() -> ChangeSet:
    nodes: list[Node] = [
        *(
            Process(
                id=f"prc_print_{part}",
                name=f"Print enclosure {part}",
                kind="fdm.print",
                parameters=params(
                    layer_height=q(0.2, "mm"), printer_profile="generic_bedslinger_220"
                ),
            )
            for part in ("base", "lid")
        ),
        Instruction(id="ins_r2_print", name="Print", order=1, text="Print the base and the lid."),
        Instruction(
            id="ins_r2_wire",
            name="Wire",
            order=2,
            text="Wire the I2C devices, the SD card and both power rails to the MCU board.",
        ),
        Instruction(
            id="ins_r2_flash",
            name="Flash and close",
            order=3,
            text="Flash the firmware, check the dashboard, then snap the lid on.",
        ),
        Test(
            id="tst_r2_logging",
            name="Logging check",
            text="Leave it running for 10 minutes; the dashboard shows a reading each interval.",
        ),
    ]
    edges = [
        edge("produces", "prc_print_base", "cmp_enclosure_base"),
        edge("produces", "prc_print_lid", "cmp_enclosure_lid"),
        edge("references", "ins_r2_print", "prc_print_base"),
        edge("references", "ins_r2_print", "prc_print_lid"),
        *(
            edge("references", "ins_r2_wire", f"cmp_{c}")
            for c in ("mcu", *I2C_DEVICES, "sd_card", "regulator", "usb_supply")
        ),
        edge("references", "ins_r2_flash", "cmp_firmware"),
        edge("references", "ins_r2_flash", "cmp_enclosure_lid"),
        edge("verifies", "tst_r2_logging", "req_log_interval"),
        edge("references", "tst_r2_logging", "cmp_dashboard"),
    ]
    return ChangeSet(
        id="cs_r2_guide",
        author="pack",
        summary="Print processes, build guide and test",
        operations=add_nodes(nodes, "make, assemble and check it")
        + add_edges(edges, "link steps to what they use"),
    )


CHANGE_SETS = (_requirements_and_functions, _components, _links, _processes_and_guide)


def change_sets() -> list[ChangeSet]:
    """Return R2's change sets, in the order they are applied."""
    return [make() for make in CHANGE_SETS]


def build_r2(registry: PackRegistry) -> ProjectVersion:
    """Build R2 from an empty project and return the final version."""
    return apply_all(PROJECT_ID, change_sets(), registry)[-1]
