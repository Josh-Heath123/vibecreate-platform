import random

import pytest

from fixtures.builders import edge, params, port, q
from fixtures.r1_enclosure import build_r1
from vibecreate.core.model.changes import (
    AddEdge,
    AddNode,
    ChangeSet,
    Operation,
    RemoveEdge,
    RemoveNode,
    UpdateNode,
    apply_change_set,
    describe,
)
from vibecreate.core.model.edges import EDGE_RULES, Edge
from vibecreate.core.model.nodes import Component, Connection, Decision, Function, Port
from vibecreate.core.model.nodes import Test as TestNode
from vibecreate.core.model.project import ProjectVersion, empty_version
from vibecreate.core.packs.registry import PackRegistry
from vibecreate.core.validation.findings import Finding


def change(*operations: Operation, id_: str = "cs_test") -> ChangeSet:
    return ChangeSet(id=id_, author="ai", summary="test", operations=list(operations))


def component(version: ProjectVersion, node_id: str) -> Component:
    node = version.node(node_id)
    assert isinstance(node, Component)
    return node


def with_port(comp: Component, new_port: Port) -> Component:
    """Return ``comp`` with the port of the same ID replaced by ``new_port``."""
    ports = [new_port if p.id == new_port.id else p for p in comp.ports]
    return comp.model_copy(update={"ports": ports})


def rejected(
    version: ProjectVersion, change_set: ChangeSet, registry: PackRegistry
) -> list[Finding]:
    result = apply_change_set(version, change_set, registry)
    assert not result.ok
    assert result.version is None
    return [f for f in result.findings if f.severity == "error"]


def test_apply_creates_the_next_version(r3: ProjectVersion, registry: PackRegistry) -> None:
    fn = Function(id="fn_track", name="Track a face")
    result = apply_change_set(r3, change(AddNode(node=fn, reason="new feature")), registry)

    assert result.ok
    assert result.version is not None
    assert result.version.version == r3.version + 1
    assert result.version.parent_version == r3.version
    assert result.version.change_set_id == "cs_test"
    assert result.version.node("fn_track") == fn
    assert r3.node("fn_track") is None


def test_update_replaces_the_node_in_place(r3: ProjectVersion, registry: PackRegistry) -> None:
    servo = component(r3, "cmp_servo_pan")
    renamed = servo.model_copy(update={"name": "Bigger pan servo"})

    result = apply_change_set(r3, change(UpdateNode(node=renamed, reason="rename")), registry)

    assert result.version is not None
    assert result.version.node("cmp_servo_pan") == renamed
    assert [n.id for n in result.version.nodes] == [n.id for n in r3.nodes]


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

    assert [(f.code, f.node_ids) for f in findings] == [("port.value_dimension", ["cmp_servo_pan"])]
    assert "'max_voltage' must be a voltage" in findings[0].message


def test_rejects_unregistered_port_type(r3: ProjectVersion, registry: PackRegistry) -> None:
    sensor = Component(
        id="cmp_sensor",
        name="Sensor",
        kind="mcu_board",
        ports=[port("prt_sensor_out", "electrical.analog_output")],
    )

    findings = rejected(r3, change(AddNode(node=sensor, reason="add sensor")), registry)

    assert [(f.code, f.node_ids) for f in findings] == [("port.unregistered_type", ["cmp_sensor"])]


def test_rejects_pwm_output_to_power_input(r3: ProjectVersion, registry: PackRegistry) -> None:
    wrong = Connection(
        id="con_wrong",
        name="GPIO to servo power",
        port_a="prt_mcu_gpio_19",
        port_b="prt_servo_tilt_power",
        connection_type="wire",
    )

    findings = rejected(r3, change(AddNode(node=wrong, reason="miswire")), registry)

    assert [(f.code, f.node_ids) for f in findings] == [
        ("fixture.incompatible_port_types", ["con_wrong", "cmp_mcu", "cmp_servo_tilt"])
    ]


def test_rejects_3v3_logic_into_flagged_5v_only_input(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    servo = component(r3, "cmp_servo_pan")
    five_volt_only = port("prt_servo_pan_signal", "electrical.pwm_input", five_volt_only=True)

    findings = rejected(
        r3, change(UpdateNode(node=with_port(servo, five_volt_only), reason="datasheet")), registry
    )

    assert [f.code for f in findings] == ["fixture.logic_level_too_low"]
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
    assert [f.code for f in findings] == ["fixture.voltage_out_of_range"] * 3


def test_rejects_m3_screw_into_m4_insert(registry: PackRegistry) -> None:
    r1 = build_r1(registry)
    insert = component(r1, "cmp_insert_1")
    m4 = port("prt_insert_1_thread", "mechanical.threaded_female", thread_diameter=q(4, "mm"))

    findings = rejected(
        r1, change(UpdateNode(node=with_port(insert, m4), reason="M4 inserts")), registry
    )

    assert [(f.code, f.node_ids) for f in findings] == [
        (
            "fixture.thread_mismatch",
            ["con_screw_1_thread__insert_1_thread", "cmp_screw_1", "cmp_insert_1"],
        )
    ]
    assert findings[0].message == "3 mm thread does not fit a 4 mm thread"


def test_rejects_connection_between_domains(r3: ProjectVersion, registry: PackRegistry) -> None:
    wrong = Connection(
        id="con_wrong",
        name="x",
        port_a="prt_mcu_gpio_19",
        port_b="prt_base_pan_pocket",
        connection_type="wire",
    )

    findings = rejected(r3, change(AddNode(node=wrong, reason="miswire")), registry)

    assert [f.code for f in findings] == ["connection.domain_mismatch"]


def test_rejects_dangling_edge(r3: ProjectVersion, registry: PackRegistry) -> None:
    dangling = edge("depends_on", "cmp_firmware", "cmp_display")

    findings = rejected(r3, change(AddEdge(edge=dangling, reason="oops")), registry)

    assert [(f.code, f.node_ids) for f in findings] == [
        ("edge.dangling", [dangling.id, "cmp_display"])
    ]


def test_rejects_removing_a_connected_node(r3: ProjectVersion, registry: PackRegistry) -> None:
    findings = rejected(r3, change(RemoveNode(node_id="cmp_web_app", reason="no app")), registry)

    assert [(f.code, f.node_ids) for f in findings][:2] == [
        (
            "change.remove_linked_node",
            [
                "cmp_web_app",
                "edg_cmp_web_app__part_of__sub_control",
                "edg_cmp_web_app__realises__fn_control",
            ],
        ),
        ("change.remove_connected_node", ["cmp_web_app", "con_firmware_api__web_app_api"]),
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
        ("edge.type_not_allowed", [backwards.id, "fn_pan", "cmp_servo_pan"])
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
        operations=[UpdateNode.model_construct(node=impostor, reason="x", op="update_node")],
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
        update={"name": "Pan servo (metal gear)", "parameters": params(stall_torque=q(0.4, "N*m"))}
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
        operations=[
            UpdateNode(node=upgraded, reason="torque margin was unverified"),
            AddNode(node=torque_test, reason="check the new margin"),
            AddEdge(
                edge=edge("verifies", "tst_pan_torque", "req_payload"), reason="what it checks"
            ),
            AddEdge(edge=edge("references", "tst_pan_torque", "cmp_servo_pan"), reason="uses"),
            *(RemoveEdge(edge_id=e, reason="issue resolved") for e in issue_edges),
            RemoveNode(node_id="iss_torque_margin", reason="replaced by tst_pan_torque"),
        ],
    )


DESCRIBE_EXPECTED = """\
~ Component cmp_servo_pan "Pan servo (metal gear)" (purchased_part.servo): name, parameters -- torque margin was unverified
+ Test tst_pan_torque "Pan torque check" -- check the new margin
+ Edge edg_tst_pan_torque__verifies__req_payload: tst_pan_torque "Pan torque check" --verifies--> req_payload "Payload" -- what it checks
+ Edge edg_tst_pan_torque__references__cmp_servo_pan: tst_pan_torque "Pan torque check" --references--> cmp_servo_pan "Pan servo (metal gear)" -- uses
- Edge edg_iss_torque_margin__references__cmp_servo_pan: iss_torque_margin "Servo torque margin unverified" --references--> cmp_servo_pan "Pan servo (metal gear)" -- issue resolved
- Edge edg_iss_torque_margin__references__cmp_servo_tilt: iss_torque_margin "Servo torque margin unverified" --references--> cmp_servo_tilt "Tilt servo" -- issue resolved
- Edge edg_iss_torque_margin__references__req_payload: iss_torque_margin "Servo torque margin unverified" --references--> req_payload "Payload" -- issue resolved
- Issue iss_torque_margin "Servo torque margin unverified" -- replaced by tst_pan_torque"""  # noqa: E501


def test_describe_renders_one_line_per_operation(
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
