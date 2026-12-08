from vibecreate.core.model.dependencies import affected_by
from vibecreate.core.model.edges import Edge, EdgeType
from vibecreate.core.model.nodes import Component, Connection, Function, Node, Port
from vibecreate.core.model.project import ProjectVersion


def comp(node_id: str, *port_ids: str) -> Component:
    ports = [Port(id=p, name=p, port_type="data.link", domain="data") for p in port_ids]
    return Component(id=node_id, name=node_id, kind="k", ports=ports)


def con(node_id: str, a: str, b: str) -> Connection:
    return Connection(id=node_id, name=node_id, port_a=a, port_b=b, connection_type="x")


def link(type_: EdgeType, source: str, target: str) -> Edge:
    return Edge(id=f"edg_{source}_{target}", type=type_, source=source, target=target)


def graph(*nodes: Node, edges: tuple[Edge, ...] = ()) -> ProjectVersion:
    return ProjectVersion(project_id="p", nodes=list(nodes), edges=list(edges))


def test_dependency_edges_are_followed_transitively_against_their_direction() -> None:
    v = graph(
        comp("cmp_a"),
        comp("cmp_b"),
        comp("cmp_c"),
        edges=(link("depends_on", "cmp_b", "cmp_a"), link("derived_from", "cmp_c", "cmp_b")),
    )

    assert affected_by(v, ["cmp_a"]) == {"cmp_b", "cmp_c"}
    assert affected_by(v, ["cmp_c"]) == set()


def test_non_dependency_edges_are_not_followed() -> None:
    v = graph(
        comp("cmp_a"),
        Function(id="fn_x", name="x"),
        comp("cmp_b"),
        edges=(link("part_of", "cmp_b", "cmp_a"), link("realises", "cmp_a", "fn_x")),
    )

    assert affected_by(v, ["cmp_a"]) == set()


def test_cycles_terminate() -> None:
    v = graph(
        comp("cmp_a", "prt_a"),
        comp("cmp_b", "prt_b"),
        con("con_ab", "prt_a", "prt_b"),
        edges=(link("depends_on", "cmp_a", "cmp_b"), link("depends_on", "cmp_b", "cmp_a")),
    )

    assert affected_by(v, ["cmp_a"]) == {"cmp_b", "con_ab"}


def test_connections_count_in_both_directions_but_are_crossed_only_once() -> None:
    # a - b - c in a row of connections.
    v = graph(
        comp("cmp_a", "prt_a"),
        comp("cmp_b", "prt_b1", "prt_b2"),
        comp("cmp_c", "prt_c"),
        con("con_ab", "prt_a", "prt_b1"),
        con("con_bc", "prt_b2", "prt_c"),
        comp("cmp_doc"),
        edges=(link("depends_on", "cmp_doc", "cmp_b"),),
    )

    assert affected_by(v, ["cmp_c"]) == {"con_bc", "cmp_b", "cmp_doc"}
    assert affected_by(v, ["cmp_a"]) == {"con_ab", "cmp_b", "cmp_doc"}
    # A changed connection affects both ends, and not beyond.
    assert affected_by(v, ["con_bc"]) == {"cmp_b", "cmp_c", "cmp_doc"}


def test_a_node_reached_by_an_edge_after_a_connection_may_still_cross() -> None:
    # b is first reached across con_ab, then again by a dependency edge: it must cross con_bc.
    v = graph(
        comp("cmp_a", "prt_a"),
        comp("cmp_b", "prt_b1", "prt_b2"),
        comp("cmp_c", "prt_c"),
        con("con_ab", "prt_a", "prt_b1"),
        con("con_bc", "prt_b2", "prt_c"),
        comp("cmp_mid"),
        edges=(link("depends_on", "cmp_mid", "cmp_a"), link("depends_on", "cmp_b", "cmp_mid")),
    )

    assert affected_by(v, ["cmp_a"]) == {"con_ab", "cmp_mid", "cmp_b", "con_bc", "cmp_c"}


def test_changed_and_unknown_nodes_are_not_reported() -> None:
    v = graph(comp("cmp_a"), comp("cmp_b"), edges=(link("depends_on", "cmp_b", "cmp_a"),))

    assert affected_by(v, ["cmp_a", "cmp_b", "cmp_missing"]) == set()
    assert affected_by(v, []) == set()


R3_PAN_SERVO_AFFECTED = {
    # The pan servo's own connections, and the components on their other side.
    "con_base_pan_pocket__servo_pan_body",
    "con_servo_pan_horn__pan_bracket_horn_mount",
    "con_mcu_gpio_18__servo_pan_signal",
    "con_supply_5v__servo_pan_power",
    "con_supply_gnd__servo_pan_gnd",
    "cmp_base",
    "cmp_pan_bracket",
    "cmp_mcu",
    "cmp_supply",
    # Firmware depends on the servo (and on the MCU); the web app is across its API.
    "cmp_firmware",
    "con_firmware_api__web_app_api",
    "cmp_web_app",
    # Print processes of the affected printed parts.
    "prc_print_base",
    "prc_print_pan_bracket",
    # Guide, test, decision and issue that reference affected nodes.
    "ins_r3_print",
    "ins_r3_pan",
    "ins_r3_tilt",
    "ins_r3_wire",
    "tst_pan_sweep",
    "dec_servos",
    "iss_torque_margin",
}

R3_TILT_CHAIN = {
    "cmp_servo_tilt",
    "cmp_tilt_bracket",
    "prc_print_tilt_bracket",
    "tst_tilt_sweep",
    "con_pan_bracket_tilt_pocket__servo_tilt_body",
    "con_servo_tilt_horn__tilt_bracket_horn_mount",
    "con_mcu_gpio_19__servo_tilt_signal",
    "con_supply_5v__servo_tilt_power",
    "con_supply_gnd__servo_tilt_gnd",
}


def test_r3_pan_servo_change(r3: ProjectVersion) -> None:
    affected = affected_by(r3, ["cmp_servo_pan"])

    assert affected == R3_PAN_SERVO_AFFECTED
    assert not affected & R3_TILT_CHAIN
    assert r3.nodes_by_id().keys() >= R3_TILT_CHAIN


def test_affected_by_does_not_mutate_the_version(r3: ProjectVersion) -> None:
    before = r3.model_dump_json()

    affected_by(r3, ["cmp_servo_pan", "cmp_supply"])

    assert r3.model_dump_json() == before
