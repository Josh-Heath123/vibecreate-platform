import random

import pytest

from fixtures import fixture_pack
from fixtures.builders import connection, edge, members, params, port, q
from fixtures.r1_enclosure import build_r1
from vibecreate.core.model.changes import (
    AddEdge,
    AddNode,
    ChangeSet,
    NodeDiff,
    Operation,
    RemoveEdge,
    RemoveNode,
    UpdateNode,
    ValueChange,
    VersionDiff,
    apply_change_set,
    describe,
    diff,
    parse_change_set,
)
from vibecreate.core.model.edges import EDGE_RULES, Edge
from vibecreate.core.model.nodes import (
    Artefact,
    Component,
    Connection,
    Decision,
    Function,
    Net,
    NetMember,
    Parameter,
    Port,
    Requirement,
    ValueTarget,
)
from vibecreate.core.model.nodes import Test as TestNode
from vibecreate.core.model.project import ProjectVersion, empty_version, validate
from vibecreate.core.packs.registry import (
    ConnectionContext,
    NetContext,
    PackRegistry,
    ValidatorContext,
)
from vibecreate.core.validation.findings import Finding, error


def change(*operations: Operation, id_: str = "cs_test") -> ChangeSet:
    return ChangeSet(id=id_, author="ai", summary="test", operations=operations)


def component(version: ProjectVersion, node_id: str) -> Component:
    node = version.node(node_id)
    assert isinstance(node, Component)
    return node


def with_port(comp: Component, new_port: Port) -> Component:
    """Return ``comp`` with the port of the same ID replaced by ``new_port``."""
    ports = tuple(new_port if p.id == new_port.id else p for p in comp.ports)
    return comp.model_copy(update={"ports": ports})


def rejected(
    version: ProjectVersion, change_set: ChangeSet, registry: PackRegistry
) -> list[Finding]:
    result = apply_change_set(version, change_set, registry)
    assert not result.ok
    assert result.version is None
    assert result.pre_existing_errors == ()
    return list(result.new_errors)


def test_apply_creates_the_next_version(r3: ProjectVersion, registry: PackRegistry) -> None:
    fn = Function(id="fn_track", name="Track a face")
    result = apply_change_set(r3, change(AddNode(node=fn, reason="new feature")), registry)

    assert result.ok
    assert result.version is not None
    assert result.version.version == r3.version + 1
    assert result.version.parent_version == r3.version
    assert result.version.change_set_id == "cs_test"
    assert result.version.node("fn_track") == fn.model_copy(
        update={"created_in": r3.version + 1, "updated_in": r3.version + 1}
    )
    assert r3.node("fn_track") is None


def test_update_replaces_the_node_in_place(r3: ProjectVersion, registry: PackRegistry) -> None:
    servo = component(r3, "cmp_servo_pan")
    renamed = servo.model_copy(update={"name": "Bigger pan servo"})

    result = apply_change_set(r3, change(UpdateNode(node=renamed, reason="rename")), registry)

    assert result.version is not None
    assert result.version.node("cmp_servo_pan") == renamed.model_copy(
        update={"updated_in": r3.version + 1}
    )
    assert [n.id for n in result.version.nodes] == [n.id for n in r3.nodes]


def test_apply_stamps_versions_and_ignores_incoming_values(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    servo = component(r3, "cmp_servo_pan")
    claims = {"created_in": 77, "updated_in": 88}
    new = r3.version + 1

    result = apply_change_set(
        r3,
        change(
            UpdateNode(node=servo.model_copy(update={"name": "x", **claims}), reason="r"),
            AddNode(node=Function(id="fn_new", name="n", **claims), reason="r"),
        ),
        registry,
    )

    assert result.version is not None
    updated, added = result.version.node("cmp_servo_pan"), result.version.node("fn_new")
    assert updated is not None and added is not None
    assert (servo.created_in, servo.updated_in) == (2, 2)
    assert (updated.created_in, updated.updated_in) == (2, new)
    assert (added.created_in, added.updated_in) == (new, new)
    unchanged = result.version.node("cmp_servo_tilt")
    assert unchanged is not None and unchanged.updated_in == 2


# --- Rejection paths required by the acceptance criteria -------------------------------


def test_rejects_wrong_unit_dimension(r3: ProjectVersion, registry: PackRegistry) -> None:
    servo = component(r3, "cmp_servo_pan")
    bad_power = port(
        "prt_servo_pan_power",
        "electrical.power_input",
        min_voltage=q(4.8, "V"),
        max_voltage=q(6, "mm"),
    )

    findings = rejected(
        r3, change(UpdateNode(node=with_port(servo, bad_power), reason="typo")), registry
    )

    assert [(f.code, f.node_ids, f.port_ids) for f in findings] == [
        ("port.value_dimension", ("cmp_servo_pan",), ("prt_servo_pan_power",))
    ]
    assert "'max_voltage' must be a voltage" in findings[0].message


def test_rejects_unregistered_port_type(r3: ProjectVersion, registry: PackRegistry) -> None:
    sensor = Component(
        id="cmp_sensor",
        name="Sensor",
        kind="electronics.mcu_board",
        ports=(port("prt_sensor_out", "electrical.analog_output"),),
    )

    findings = rejected(r3, change(AddNode(node=sensor, reason="add sensor")), registry)

    assert [(f.code, f.node_ids, f.port_ids) for f in findings] == [
        ("port.unregistered_type", ("cmp_sensor",), ("prt_sensor_out",))
    ]


def test_rejects_pwm_output_to_power_input(r3: ProjectVersion, registry: PackRegistry) -> None:
    wrong = Connection(
        id="con_wrong",
        name="GPIO to servo power",
        port_a="prt_mcu_gpio_19",
        port_b="prt_servo_tilt_power",
        connection_type="electrical.wire",
    )

    findings = rejected(r3, change(AddNode(node=wrong, reason="miswire")), registry)

    assert [(f.code, f.node_ids, f.port_ids) for f in findings] == [
        (
            "fixture.incompatible_port_types",
            ("con_wrong", "cmp_mcu", "cmp_servo_tilt"),
            ("prt_mcu_gpio_19", "prt_servo_tilt_power"),
        )
    ]


def test_rejects_3v3_logic_into_flagged_5v_only_input(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    servo = component(r3, "cmp_servo_pan")
    five_volt_only = port("prt_servo_pan_signal", "electrical.pwm_input", five_volt_only=True)

    findings = rejected(
        r3, change(UpdateNode(node=with_port(servo, five_volt_only), reason="datasheet")), registry
    )

    assert [f.code for f in findings] == ["electronics.logic_level_too_low"]
    assert findings[0].node_ids[0] == "con_mcu_gpio_18__servo_pan_signal"


def test_rejects_supply_voltage_outside_input_range(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    supply = component(r3, "cmp_supply")
    twelve_volt = port(
        "prt_supply_5v", "electrical.power_output", voltage=q(12, "V"), max_current=q(3, "A")
    )

    findings = rejected(
        r3, change(UpdateNode(node=with_port(supply, twelve_volt), reason="swap")), registry
    )

    # Both servos and the MCU are fed from this output.
    assert [f.code for f in findings] == ["electronics.voltage_out_of_range"] * 3


def test_rejects_m3_screw_into_m4_insert(registry: PackRegistry) -> None:
    r1 = build_r1(registry)
    insert = component(r1, "cmp_insert_1")
    m4 = port("prt_insert_1_thread", "mechanical.threaded_female", thread="M4")

    findings = rejected(
        r1, change(UpdateNode(node=with_port(insert, m4), reason="M4 inserts")), registry
    )

    assert [(f.code, f.node_ids, f.port_ids) for f in findings] == [
        (
            "mechanical.thread_mismatch",
            ("con_screw_1_thread__insert_1_thread", "cmp_screw_1", "cmp_insert_1"),
            ("prt_screw_1_thread", "prt_insert_1_thread"),
        )
    ]
    assert findings[0].message == "M3 thread does not fit M4"


def test_rejects_connection_between_domains(r3: ProjectVersion, registry: PackRegistry) -> None:
    wrong = Connection(
        id="con_wrong",
        name="x",
        port_a="prt_mcu_gpio_19",
        port_b="prt_base_pan_pocket",
        connection_type="electrical.wire",
    )

    findings = rejected(r3, change(AddNode(node=wrong, reason="miswire")), registry)

    assert [f.code for f in findings] == ["connection.domain_mismatch"]


def test_rejects_dangling_edge(r3: ProjectVersion, registry: PackRegistry) -> None:
    dangling = edge("depends_on", "cmp_firmware", "cmp_display")

    findings = rejected(r3, change(AddEdge(edge=dangling, reason="oops")), registry)

    assert [(f.code, f.node_ids) for f in findings] == [
        ("edge.dangling", (dangling.id, "cmp_display"))
    ]


def test_rejects_removing_a_connected_node(r3: ProjectVersion, registry: PackRegistry) -> None:
    findings = rejected(r3, change(RemoveNode(node_id="cmp_web_app", reason="no app")), registry)

    assert [(f.code, f.node_ids) for f in findings][:2] == [
        (
            "change.remove_linked_node",
            (
                "cmp_web_app",
                "edg_cmp_web_app__part_of__sub_control",
                "edg_cmp_web_app__realises__fn_control",
            ),
        ),
        ("change.remove_connected_node", ("cmp_web_app", "con_firmware_api__web_app_api")),
    ]


def test_removing_a_node_with_its_edges_and_connections_is_allowed(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    operations: list[Operation] = [
        RemoveEdge(edge_id="edg_cmp_web_app__part_of__sub_control", reason="no app"),
        RemoveEdge(edge_id="edg_cmp_web_app__realises__fn_control", reason="no app"),
        RemoveNode(node_id="con_firmware_api__web_app_api", reason="no app"),
        RemoveNode(node_id="cmp_web_app", reason="no app"),
    ]

    result = apply_change_set(r3, change(*operations), registry)

    assert result.ok, result.findings
    assert result.version is not None
    assert result.version.node("cmp_web_app") is None


def test_rejects_edge_type_not_allowed_between_node_types(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    backwards = edge("realises", "fn_pan", "cmp_servo_pan")

    findings = rejected(r3, change(AddEdge(edge=backwards, reason="oops")), registry)

    assert [(f.code, f.node_ids) for f in findings] == [
        ("edge.type_not_allowed", (backwards.id, "fn_pan", "cmp_servo_pan"))
    ]


# --- Other rejection paths -------------------------------------------------------------


@pytest.mark.parametrize(
    ("operation", "code"),
    [
        (AddNode(node=Function(id="fn_pan", name="again"), reason="dup"), "change.id_exists"),
        (UpdateNode(node=Function(id="fn_new", name="n"), reason="x"), "change.node_missing"),
        (
            UpdateNode(node=Decision(id="dec_x", name="d", choice="c", rationale="r"), reason="x"),
            "change.node_missing",
        ),
        (RemoveNode(node_id="cmp_nothing", reason="x"), "change.node_missing"),
        (RemoveEdge(edge_id="edg_nothing", reason="x"), "change.edge_missing"),
        (AddEdge(edge=edge("realises", "cmp_mcu", "fn_pan"), reason="x"), None),
    ],
)
def test_operation_preconditions(
    r3: ProjectVersion, registry: PackRegistry, operation: Operation, code: str | None
) -> None:
    result = apply_change_set(r3, change(operation), registry)

    assert [f.code for f in result.findings if f.severity == "error"] == ([code] if code else [])


def test_update_may_not_change_a_node_type(r3: ProjectVersion, registry: PackRegistry) -> None:
    # ID prefixes make this impossible for validated nodes; bypass validation to test the
    # check that guards it anyway.
    impostor = Function.model_construct(id="cmp_mcu", name="x", type="function")
    change_set = ChangeSet.model_construct(
        id="cs_test",
        author="ai",
        summary="x",
        operations=(UpdateNode.model_construct(node=impostor, reason="x", op="update_node"),),
    )

    findings = rejected(r3, change_set, registry)

    assert [f.code for f in findings] == ["change.type_changed"]


def test_change_set_round_trips_through_json(r3: ProjectVersion) -> None:
    change_set = upgrade_pan_servo(r3)

    assert ChangeSet.model_validate_json(change_set.model_dump_json()) == change_set


# --- Purity ----------------------------------------------------------------------------


def random_change_set(version: ProjectVersion, rng: random.Random, index: int) -> ChangeSet:
    """A random mix of valid and invalid operations against ``version``."""
    node_ids = [n.id for n in version.nodes] + ["cmp_missing"]
    edge_ids = [e.id for e in version.edges] + ["edg_missing"]
    operations: list[Operation] = []
    for step in range(rng.randint(1, 6)):
        choice = rng.randrange(5)
        if choice == 0:
            operations.append(RemoveNode(node_id=rng.choice(node_ids), reason="r"))
        elif choice == 1:
            operations.append(RemoveEdge(edge_id=rng.choice(edge_ids), reason="r"))
        elif choice == 2:
            node = rng.choice(version.nodes)
            operations.append(
                UpdateNode(node=node.model_copy(update={"name": f"renamed {step}"}), reason="r")
            )
        elif choice == 3:
            edge_type = rng.choice(list(EDGE_RULES))
            new_edge = Edge.model_validate(
                {
                    "id": f"edg_random_{index}_{step}",
                    "type": edge_type,
                    "source": rng.choice(node_ids),
                    "target": rng.choice(node_ids),
                }
            )
            operations.append(AddEdge(edge=new_edge, reason="r"))
        else:
            operations.append(
                AddNode(node=Function(id=f"fn_random_{index}_{step}", name="f"), reason="r")
            )
    return change(*operations, id_=f"cs_random_{index}")


def test_apply_never_mutates_its_inputs(r3: ProjectVersion, registry: PackRegistry) -> None:
    rng = random.Random(2002)
    before_json = r3.model_dump_json()
    node_objects = list(r3.nodes)
    outcomes = set()

    for index in range(200):
        change_set = random_change_set(r3, rng, index)
        change_set_json = change_set.model_dump_json()

        result = apply_change_set(r3, change_set, registry)

        outcomes.add(result.ok)
        assert r3.model_dump_json() == before_json
        assert all(a is b for a, b in zip(r3.nodes, node_objects, strict=True))
        assert change_set.model_dump_json() == change_set_json
        if result.version is not None:
            assert result.version is not r3
            assert result.version.version == r3.version + 1

    # The generator must exercise both outcomes for the test to mean anything.
    assert outcomes == {True, False}


# --- describe --------------------------------------------------------------------------


def upgrade_pan_servo(r3: ProjectVersion) -> ChangeSet:
    servo = component(r3, "cmp_servo_pan")
    upgraded = servo.model_copy(
        update={
            "name": "Pan servo (metal gear)",
            "parameters": params(stall_torque=q(0.4, "N*m")),
        }
    )
    torque_test = TestNode(
        id="tst_pan_torque",
        name="Pan torque check",
        text="Hold the 150 g payload at full extension for 10 s without stalling.",
    )
    issue_edges = [e.id for e in r3.edges if e.source == "iss_torque_margin"]
    return ChangeSet(
        id="cs_upgrade_pan_servo",
        author="ai",
        summary="Use a stronger pan servo and replace the torque issue with a test",
        operations=(
            UpdateNode(node=upgraded, reason="torque margin was unverified"),
            AddNode(node=torque_test, reason="check the new margin"),
            AddEdge(
                edge=edge("verifies", "tst_pan_torque", "req_payload"), reason="what it checks"
            ),
            AddEdge(edge=edge("references", "tst_pan_torque", "cmp_servo_pan"), reason="uses"),
            *(RemoveEdge(edge_id=e, reason="issue resolved") for e in issue_edges),
            RemoveNode(node_id="iss_torque_margin", reason="replaced by tst_pan_torque"),
        ),
    )


DESCRIBE_EXPECTED = """\
~ Component cmp_servo_pan "Pan servo (metal gear)" (purchased_part.servo) -- torque margin was unverified
  ~ cmp_servo_pan.name: Pan servo -> Pan servo (metal gear)
  ~ cmp_servo_pan.parameters.stall_torque: 0.25 m * N -> 0.4 m * N
+ Test tst_pan_torque "Pan torque check" -- check the new margin
+ Edge edg_tst_pan_torque__verifies__req_payload: tst_pan_torque "Pan torque check" --verifies--> req_payload "Payload" -- what it checks
+ Edge edg_tst_pan_torque__references__cmp_servo_pan: tst_pan_torque "Pan torque check" --references--> cmp_servo_pan "Pan servo (metal gear)" -- uses
- Edge edg_iss_torque_margin__references__cmp_servo_pan: iss_torque_margin "Servo torque margin unverified" --references--> cmp_servo_pan "Pan servo (metal gear)" -- issue resolved
- Edge edg_iss_torque_margin__references__cmp_servo_tilt: iss_torque_margin "Servo torque margin unverified" --references--> cmp_servo_tilt "Tilt servo" -- issue resolved
- Edge edg_iss_torque_margin__references__req_payload: iss_torque_margin "Servo torque margin unverified" --references--> req_payload "Payload" -- issue resolved
- Issue iss_torque_margin "Servo torque margin unverified" -- replaced by tst_pan_torque"""  # noqa: E501


def test_describe_renders_operations_with_changed_values(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    change_set = upgrade_pan_servo(r3)

    assert describe(change_set, r3) == DESCRIBE_EXPECTED
    assert apply_change_set(r3, change_set, registry).ok


def test_describe_handles_unknown_ids() -> None:
    change_set = change(
        RemoveNode(node_id="cmp_x", reason="a"), RemoveEdge(edge_id="edg_x", reason="b")
    )

    assert describe(change_set, empty_version("p")) == (
        "- cmp_x (not found) -- a\n- edg_x (not found) -- b"
    )


# --- v0.2 rejection paths --------------------------------------------------------------


def test_rejects_unregistered_connection_type(r2: ProjectVersion, registry: PackRegistry) -> None:
    glued = Connection(
        id="con_glued",
        name="glued",
        port_a="prt_enclosure_lid_rim",
        port_b="prt_enclosure_base_rim",
        connection_type="mechanical.glue",
    )

    findings = rejected(r2, change(AddNode(node=glued, reason="glue it")), registry)

    assert [(f.code, f.port_ids) for f in findings] == [
        ("connection.unregistered_type", ("prt_enclosure_lid_rim", "prt_enclosure_base_rim"))
    ]


def test_rejects_connection_type_for_the_wrong_domain(
    r2: ProjectVersion, registry: PackRegistry
) -> None:
    second_link = Connection(
        id="con_wrong_type",
        name="x",
        port_a="prt_enclosure_lid_rim",
        port_b="prt_enclosure_base_rim",
        connection_type="electrical.wire",
    )

    findings = rejected(r2, change(AddNode(node=second_link, reason="oops")), registry)

    assert [f.code for f in findings] == ["connection.domain_not_allowed"]
    assert "may not join mechanical ports" in findings[0].message


def test_rejects_max_connections_exceeded(r2: ProjectVersion, registry: PackRegistry) -> None:
    mcu = component(r2, "cmp_mcu")
    second_spi = port("prt_mcu_spi_2", "electrical.spi_controller")
    mcu = mcu.model_copy(update={"ports": (*mcu.ports, second_spi)})
    extra = connection("prt_mcu_spi_2", "prt_sd_card_spi", "electrical.wire")

    findings = rejected(
        r2,
        change(UpdateNode(node=mcu, reason="2nd bus"), AddNode(node=extra, reason="2nd bus")),
        registry,
    )

    assert [(f.code, f.node_ids, f.port_ids) for f in findings] == [
        (
            "port.max_connections",
            ("cmp_sd_card", "con_mcu_spi__sd_card_spi", extra.id),
            ("prt_sd_card_spi",),
        )
    ]


def test_net_membership_does_not_count_toward_max_connections(
    r2: ProjectVersion, registry: PackRegistry
) -> None:
    # The SD card's SPI port is in one connection (its maximum); adding it to a net is
    # rejected only because SPI targets may not be members of a power rail.
    rail = r2.node("net_3v3")
    assert isinstance(rail, Net)
    findings = rejected(
        r2,
        change(
            UpdateNode(
                node=rail.model_copy(
                    update={"members": (*rail.members, NetMember(port_id="prt_sd_card_spi"))}
                ),
                reason="x",
            )
        ),
        registry,
    )

    assert [f.code for f in findings] == ["net.member_type_not_allowed"]


def test_rejects_a_port_in_two_nets(r2: ProjectVersion, registry: PackRegistry) -> None:
    second_bus = Net(
        id="net_i2c_2",
        name="second bus",
        net_type="electrical.i2c_bus",
        members=(
            NetMember(port_id="prt_sensor_i2c", role="target"),
            NetMember(port_id="prt_rtc_i2c", role="target"),
        ),
    )

    findings = rejected(r2, change(AddNode(node=second_bus, reason="split bus")), registry)

    assert [(f.code, f.node_ids, f.port_ids) for f in findings] == [
        # The electronics pack's bus roles: the second bus has no SDA and SCL pins.
        ("net.role_count", ("net_i2c_2",), ()),
        ("net.role_count", ("net_i2c_2",), ()),
        ("port.multiple_nets", ("cmp_sensor", "net_i2c", "net_i2c_2"), ("prt_sensor_i2c",)),
        ("port.multiple_nets", ("cmp_rtc", "net_i2c", "net_i2c_2"), ("prt_rtc_i2c",)),
    ]


def test_rejects_a_port_type_that_is_not_a_net_member_type(
    r2: ProjectVersion, registry: PackRegistry
) -> None:
    bus = Net(
        id="net_wrong",
        name="x",
        net_type="electrical.i2c_bus",
        members=members("prt_mcu_spi", "prt_display_bezel"),
    )

    findings = rejected(r2, change(AddNode(node=bus, reason="oops")), registry)

    assert [(f.code, f.port_ids) for f in findings] == [
        ("net.member_type_not_allowed", ("prt_mcu_spi",)),
        ("net.member_type_not_allowed", ("prt_display_bezel",)),
        # An I2C bus declares roles, so its members need them, and it needs SDA and SCL.
        ("net.role_missing", ("prt_mcu_spi", "prt_display_bezel")),
        ("net.role_count", ()),
        ("net.role_count", ()),
    ]


def test_net_structure_findings(r2: ProjectVersion, registry: PackRegistry) -> None:
    bus = Net(
        id="net_odd",
        name="x",
        net_type="electrical.can_bus",
        members=members("prt_missing", "prt_missing"),
    )

    findings = rejected(r2, change(AddNode(node=bus, reason="oops")), registry)

    assert [f.code for f in findings] == [
        "net.unregistered_type",
        "net.duplicate_member",
        "net.unknown_port",
    ]


def test_rejects_generated_from_without_input_version(
    r2: ProjectVersion, registry: PackRegistry
) -> None:
    artefact = Artefact(id="art_x", name="x", path="x.3mf", media_type="model/3mf")
    no_version = edge("generated_from", "art_x", "cmp_enclosure_base")
    with_version = edge("depends_on", "art_x", "cmp_enclosure_lid", input_version=3)

    findings = rejected(
        r2,
        change(
            AddNode(node=artefact, reason="x"),
            AddEdge(edge=no_version, reason="x"),
            AddEdge(edge=with_version, reason="x"),
        ),
        registry,
    )

    assert [(f.code, f.node_ids) for f in findings] == [
        ("edge.input_version_missing", (no_version.id,)),
        ("edge.input_version_not_allowed", (with_version.id,)),
    ]


def test_rejects_requirement_dimension_mismatch(r2: ProjectVersion, registry: PackRegistry) -> None:
    requirement = r2.node("req_log_interval")
    assert isinstance(requirement, Requirement)
    in_volts = requirement.model_copy(
        update={"target": ValueTarget(value=q(60, "V"), comparison="le")}
    )

    findings = rejected(r2, change(UpdateNode(node=in_volts, reason="typo")), registry)

    assert [(f.code, f.node_ids) for f in findings] == [
        ("requirement.dimension_mismatch", ("req_log_interval", "cmp_firmware"))
    ]


# --- Net validators --------------------------------------------------------------------


def test_duplicate_i2c_address_is_an_error(r2: ProjectVersion, registry: PackRegistry) -> None:
    rtc = component(r2, "cmp_rtc")
    clash = port("prt_rtc_i2c", "electrical.i2c_target", address=0x3C)

    findings = rejected(
        r2, change(UpdateNode(node=with_port(rtc, clash), reason="other module")), registry
    )

    assert [(f.code, f.node_ids, f.port_ids) for f in findings] == [
        (
            "electronics.i2c_address_conflict",
            ("net_i2c", "cmp_rtc", "cmp_display"),
            ("prt_rtc_i2c", "prt_display_i2c"),
        )
    ]


def test_power_rail_budget_is_an_error(r2: ProjectVersion, registry: PackRegistry) -> None:
    sd_card = component(r2, "cmp_sd_card")
    hungry = port(
        "prt_sd_card_vdd",
        "electrical.power_input",
        min_voltage=q(2.7, "V"),
        max_voltage=q(3.6, "V"),
        current_draw=q(0.5, "A"),
    )

    findings = rejected(
        r2, change(UpdateNode(node=with_port(sd_card, hungry), reason="faster card")), registry
    )

    assert [(f.code, f.node_ids, f.port_ids) for f in findings] == [
        ("electronics.rail_budget_exceeded", ("net_3v3", "cmp_regulator"), ("prt_regulator_3v3",))
    ]
    assert findings[0].message == "rail net_3v3 draws 0.603 A but its supply gives 0.3 A"


# --- Only new errors block -------------------------------------------------------------


def test_a_version_with_a_known_error_accepts_an_unrelated_change(
    r1: ProjectVersion, registry: PackRegistry
) -> None:
    def no_pla(version: ProjectVersion, ctx: ValidatorContext) -> list[Finding]:
        return [
            error("strict.no_pla", f"{c.id} is PLA", c.id)
            for c in version.components()
            if c.parameters.get("material") == Parameter(value="PLA")
        ]

    # A stricter rule registered after the fact: R1 now has two known errors.
    registry.for_pack("strict").validator("no_pla", no_pla)
    known = [f.key for f in validate(r1, registry) if f.severity == "error"]
    assert known == [
        ("strict.no_pla", ("cmp_base",), (), None),
        ("strict.no_pla", ("cmp_lid",), (), None),
    ]

    unrelated = apply_change_set(
        r1, change(AddNode(node=Function(id="fn_mount", name="Wall mount"), reason="new")), registry
    )
    assert unrelated.ok
    assert unrelated.new_errors == ()
    assert [f.key for f in unrelated.pre_existing_errors] == known
    assert [f.key for f in unrelated.findings if f.severity == "error"] == known

    # A change that adds a different error is still rejected.
    display = component(r1, "cmp_display")
    new_part = display.model_copy(update={"id": "cmp_display_2", "ports": ()})
    pla_part = Component(
        id="cmp_spacer",
        name="Spacer",
        kind="mechanical.printed_part",
        parameters=params(material="PLA"),
    )
    blocked = apply_change_set(
        r1,
        change(AddNode(node=new_part, reason="x"), AddNode(node=pla_part, reason="x")),
        registry,
    )
    assert not blocked.ok
    assert [f.key for f in blocked.new_errors] == [("strict.no_pla", ("cmp_spacer",), (), None)]
    assert len(blocked.pre_existing_errors) == 2


def test_warnings_never_block(r2: ProjectVersion, registry: PackRegistry) -> None:
    firmware = component(r2, "cmp_firmware")
    slow = firmware.model_copy(update={"parameters": params(log_interval=q(5, "min"))})

    result = apply_change_set(r2, change(UpdateNode(node=slow, reason="save power")), registry)

    assert result.ok
    assert [(f.severity, f.code) for f in result.findings] == [("warning", "requirement.unmet")]


# --- Pack failures ---------------------------------------------------------------------


def broken_rule(ctx: ConnectionContext) -> list[Finding]:
    raise ZeroDivisionError("division by zero")


def broken_validator(version: ProjectVersion, ctx: ValidatorContext) -> list[Finding]:
    raise KeyError("missing")


def test_a_crashing_rule_becomes_a_finding(r1: ProjectVersion) -> None:
    lenient = PackRegistry()
    fixture_pack.register_all(lenient)
    buggy = lenient.for_pack("buggy")
    buggy.compatibility_rule("mechanical.lid_joint", "mechanical.lid_joint", broken_rule)
    buggy.validator("everything", broken_validator)

    findings = validate(r1, lenient)

    assert [(f.severity, f.code, f.node_ids, f.port_ids) for f in findings] == [
        (
            "error",
            "pack.rule_failed",
            ("con_lid_rim__base_rim", "cmp_lid", "cmp_base"),
            ("prt_lid_rim", "prt_base_rim"),
        ),
        ("error", "pack.rule_failed", (), ()),
    ]
    assert findings[0].message == (
        "pack 'buggy' rule 'broken_rule' raised ZeroDivisionError: division by zero"
    )
    assert findings[1].message == "pack 'buggy' rule 'everything' raised KeyError: 'missing'"
    assert [f.rule for f in findings] == ["buggy:broken_rule", "buggy:everything"]
    # The same failure on the previous version is not new, so the project stays editable.
    result = apply_change_set(
        r1, change(AddNode(node=Function(id="fn_x", name="x"), reason="x")), lenient
    )
    assert result.ok
    assert len(result.pre_existing_errors) == 2


def test_a_second_crashing_validator_is_a_new_error(r1: ProjectVersion) -> None:
    def crashes_on_mounts(version: ProjectVersion, ctx: ValidatorContext) -> list[Finding]:
        if version.node("fn_mount") is not None:
            raise ValueError("cannot handle mounts")
        return []

    lenient = PackRegistry()
    fixture_pack.register_all(lenient)
    lenient.for_pack("buggy").validator("everything", broken_validator)
    lenient.for_pack("buggy").validator("mounts", crashes_on_mounts)
    known = validate(r1, lenient)
    assert [f.rule for f in known] == ["buggy:everything"]

    result = apply_change_set(
        r1, change(AddNode(node=Function(id="fn_mount", name="Mount"), reason="x")), lenient
    )

    # Both failures have code pack.rule_failed and no node IDs; the rule tells them apart.
    assert not result.ok
    assert [(f.code, f.rule) for f in result.new_errors] == [("pack.rule_failed", "buggy:mounts")]
    assert [f.rule for f in result.pre_existing_errors] == ["buggy:everything"]


def test_a_crashing_rule_raises_in_strict_mode(r1: ProjectVersion, registry: PackRegistry) -> None:
    registry.for_pack("buggy").compatibility_rule(
        "mechanical.lid_joint", "mechanical.lid_joint", broken_rule
    )

    with pytest.raises(ZeroDivisionError):
        validate(r1, registry)


def test_a_crashing_net_validator_becomes_a_finding(r2: ProjectVersion) -> None:
    def broken_net(ctx: NetContext) -> list[Finding]:
        raise RuntimeError("boom")

    lenient = PackRegistry()
    fixture_pack.register_all(lenient)
    lenient.for_pack("buggy").net_type("api_bus", ["data.http_server"], validator=broken_net)
    api_bus = Net(
        id="net_api",
        name="api",
        net_type="api_bus",
        members=members("prt_firmware_api", "prt_firmware_api_2"),
    )
    firmware = component(r2, "cmp_firmware")
    firmware = firmware.model_copy(
        update={"ports": (*firmware.ports, port("prt_firmware_api_2", "data.http_server"))}
    )
    version = r2.model_copy(
        update={
            "nodes": (*(firmware if n.id == firmware.id else n for n in r2.nodes), api_bus),
        }
    )

    findings = validate(version, lenient)

    assert [(f.code, f.node_ids) for f in findings] == [("pack.rule_failed", ("net_api",))]
    assert findings[0].message == "pack 'buggy' rule 'api_bus validator' raised RuntimeError: boom"


# --- parse_change_set ------------------------------------------------------------------


def test_parse_change_set_accepts_valid_input(r3: ProjectVersion) -> None:
    change_set = upgrade_pan_servo(r3)

    assert parse_change_set(change_set.model_dump(mode="json")) == change_set
    assert parse_change_set(change_set.model_dump_json()) == change_set


def test_parse_change_set_turns_schema_errors_into_findings() -> None:
    data = {
        "id": "cmp_wrong",
        "author": "ai",
        "summary": "x",
        "operations": [
            {"op": "add_node", "reason": "x", "node": {"type": "function", "id": "fn_ok"}},
            {"op": "fly", "reason": "x"},
        ],
    }

    findings = parse_change_set(data)

    assert isinstance(findings, list)
    assert {f.code for f in findings} == {"schema.invalid"}
    messages = [f.message for f in findings]
    assert messages[0].startswith("id: Value error, 'cmp_wrong' is not a valid change_set ID")
    assert any(
        m.startswith("operations.0.add_node.node.function.name: Field required") for m in messages
    )
    assert any(m.startswith("operations.1: Input tag 'fly'") for m in messages)
    not_json = parse_change_set("not json")
    assert isinstance(not_json, list)
    assert [f.code for f in not_json] == ["schema.invalid"]


# --- diff ------------------------------------------------------------------------------


def test_diff_reports_values_and_ignores_version_stamps(
    r1: ProjectVersion, registry: PackRegistry
) -> None:
    board = component(r1, "cmp_board")
    m25 = port(
        "prt_board_hole_1",
        "mechanical.clearance_hole",
        hole_diameter=q(2.7, "mm"),
        thread="M2.5",
        x=q(3.5, "mm"),
        y=q(3.5, "mm"),
    )
    removed_edge = "edg_tst_r1_fit__references__cmp_board"
    after = r1.model_copy(
        update={
            "nodes": (
                *(
                    with_port(board, m25).model_copy(update={"updated_in": 9})
                    if n.id == "cmp_board"
                    else n.model_copy(update={"updated_in": 9})
                    for n in r1.nodes
                    if n.id != "tst_r1_fit"
                ),
                Function(id="fn_new", name="n"),
            ),
            "edges": tuple(e for e in r1.edges if e.id != removed_edge),
        }
    )

    result = diff(r1, after)

    assert result.added_nodes == ("fn_new",)
    assert result.removed_nodes == ("tst_r1_fit",)
    assert result.removed_edges == (removed_edge,)
    assert result.added_edges == () and result.changed_edges == ()
    assert result.changed_nodes == (
        NodeDiff(
            node_id="cmp_board",
            changes=(
                ValueChange(
                    path=("ports", "prt_board_hole_1", "properties", "hole_diameter"),
                    before=q(3.2, "mm"),
                    after=q(2.7, "mm"),
                ),
                ValueChange(
                    path=("ports", "prt_board_hole_1", "properties", "thread"),
                    before="M3",
                    after="M2.5",
                ),
            ),
        ),
    )
    assert diff(r1, r1).is_empty
    assert not result.is_empty
    # Values are serialised as JSON for the review UI (they load back as plain JSON values).
    as_json = result.model_dump_json()
    assert VersionDiff.model_validate_json(as_json).model_dump_json() == as_json
    assert '"before":{"value":3.2,"unit":"millimeter"}' in as_json


def test_diff_covers_fields_parameters_ports_and_edges(r3: ProjectVersion) -> None:
    servo = component(r3, "cmp_servo_pan")
    changed = servo.model_copy(
        update={
            "description": "metal gear",
            "parameters": params(stall_torque=q(0.25, "N*m"), mass=q(9, "g")),
            "ports": (
                *servo.ports[1:],
                servo.ports[0].model_copy(update={"name": "spline"}),
                port("prt_servo_pan_led", "electrical.ground"),
            ),
        }
    )
    edge_id = "edg_cmp_firmware__depends_on__cmp_mcu"
    moved = next(e for e in r3.edges if e.id == edge_id).model_copy(update={"target": "cmp_supply"})
    after = r3.model_copy(
        update={
            "nodes": tuple(changed if n.id == servo.id else n for n in r3.nodes),
            "edges": tuple(moved if e.id == edge_id else e for e in r3.edges),
        }
    )

    result = diff(r3, after)

    assert [(c.path, c.before, c.after) for c in result.changed_nodes[0].changes] == [
        (("description",), "", "metal gear"),
        (("parameters", "mass"), None, q(9, "g")),
        (("ports", "prt_servo_pan_horn", "name"), "servo_pan_horn", "spline"),
        (("ports", "prt_servo_pan_led"), None, changed.ports[-1]),
    ]
    assert [(c.path, c.before, c.after) for c in result.changed_edges[0].changes] == [
        (("target",), "cmp_mcu", "cmp_supply")
    ]


# --- describe for an R2 change set -----------------------------------------------------


def swap_sensor(r2: ProjectVersion) -> ChangeSet:
    sensor = component(r2, "cmp_sensor")
    firmware = component(r2, "cmp_firmware")
    return ChangeSet(
        id="cs_swap_sensor",
        author="ai",
        summary="Use the sensor's second address and log every 5 s",
        operations=(
            UpdateNode(
                node=with_port(
                    sensor.model_copy(
                        update={"name": "Temperature and humidity sensor (ADDR high)"}
                    ),
                    port("prt_sensor_i2c", "electrical.i2c_target", address=0x45, device="sht31"),
                ),
                reason="ADDR pin tied high",
            ),
            UpdateNode(
                node=firmware.model_copy(update={"parameters": params(log_interval=q(5, "s"))}),
                reason="finer logging",
            ),
            AddNode(
                node=Decision(
                    id="dec_sensor_address",
                    name="Sensor at 0x45",
                    choice="Tie ADDR high",
                    rationale="Frees 0x44 for a second sensor later.",
                    alternatives=("Keep 0x44",),
                ),
                reason="record why",
            ),
            AddEdge(edge=edge("references", "dec_sensor_address", "cmp_sensor"), reason="about"),
        ),
    )


R2_DESCRIBE_EXPECTED = """\
~ Component cmp_sensor "Temperature and humidity sensor (ADDR high)" (purchased_part.sensor) -- ADDR pin tied high
  ~ cmp_sensor.name: Temperature and humidity sensor -> Temperature and humidity sensor (ADDR high)
  ~ cmp_sensor.prt_sensor_i2c.address: 68 -> 69
~ Component cmp_firmware "Logger firmware" (firmware.module) -- finer logging
  ~ cmp_firmware.parameters.log_interval: 10 s -> 5 s
+ Decision dec_sensor_address "Sensor at 0x45" -- record why
+ Edge edg_dec_sensor_address__references__cmp_sensor: dec_sensor_address "Sensor at 0x45" --references--> cmp_sensor "Temperature and humidity sensor (ADDR high)" -- about"""  # noqa: E501


def test_describe_r2_change_set_with_values(r2: ProjectVersion, registry: PackRegistry) -> None:
    change_set = swap_sensor(r2)

    assert describe(change_set, r2) == R2_DESCRIBE_EXPECTED
    assert apply_change_set(r2, change_set, registry).ok


def test_describe_update_without_changes_and_unknown_node(r3: ProjectVersion) -> None:
    servo = component(r3, "cmp_servo_pan")
    change_set = change(
        UpdateNode(node=servo, reason="touch"),
        UpdateNode(node=Function(id="fn_nothing", name="n"), reason="x"),
    )

    assert describe(change_set, r3).splitlines()[1::2] == ["  (no changes)", "  (not found)"]
