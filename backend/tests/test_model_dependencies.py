import pytest

from fixtures.builders import (
    add_nodes,
    apply_all,
    connection,
    edge,
    members,
    params,
    port,
    q,
    replace_node,
)
from vibecreate.core.model.changes import AddEdge, AddNode, ChangeSet, UpdateNode, apply_change_set
from vibecreate.core.model.dependencies import (
    NodeChange,
    affected_by,
    changes_between,
    impact,
    is_artefact_stale,
)
from vibecreate.core.model.edges import Edge, EdgeType
from vibecreate.core.model.frozen import FrozenDict
from vibecreate.core.model.nodes import (
    Artefact,
    Component,
    Connection,
    Function,
    Net,
    Node,
    Parameters,
    Port,
)
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.registry import PackRegistry

# --- Small graphs --------------------------------------------------------------------


def walk_registry() -> PackRegistry:
    """``link`` connections and ``bus`` nets are coupled on ``size``; ``loose`` is a boundary."""
    registry = PackRegistry(strict=True)
    pack = registry.for_pack("test")
    pack.connection_type("link", ["data"], "coupled", ["size"])
    pack.connection_type("loose", ["data"])
    pack.net_type("bus", ["data.link"], "coupled", ["size"])
    return registry


def comp(node_id: str, *port_ids: str) -> Component:
    ports = tuple(Port(id=p, name=p, port_type="data.link") for p in port_ids)
    return Component(id=node_id, name=node_id, kind="k", ports=ports)


def con(node_id: str, a: str, b: str, connection_type: str = "loose") -> Connection:
    return Connection(id=node_id, name=node_id, port_a=a, port_b=b, connection_type=connection_type)


def link(type_: EdgeType, source: str, target: str) -> Edge:
    return Edge(id=f"edg_{source}_{target}", type=type_, source=source, target=target)


def graph(*nodes: Node, edges: tuple[Edge, ...] = ()) -> ProjectVersion:
    return ProjectVersion(project_id="p", nodes=nodes, edges=edges)


def row(connection_type: str) -> ProjectVersion:
    """a - b - c in a row of connections, and a document that depends on b."""
    return graph(
        comp("cmp_a", "prt_a"),
        comp("cmp_b", "prt_b1", "prt_b2"),
        comp("cmp_c", "prt_c"),
        con("con_ab", "prt_a", "prt_b1", connection_type),
        con("con_bc", "prt_b2", "prt_c", connection_type),
        comp("cmp_doc"),
        edges=(link("depends_on", "cmp_doc", "cmp_b"),),
    )


def test_dependency_edges_are_followed_transitively_against_their_direction() -> None:
    v = graph(
        comp("cmp_a"),
        comp("cmp_b"),
        comp("cmp_c"),
        edges=(link("depends_on", "cmp_b", "cmp_a"), link("derived_from", "cmp_c", "cmp_b")),
    )

    assert affected_by(v, ["cmp_a"], PackRegistry()) == {"cmp_b", "cmp_c"}
    assert affected_by(v, ["cmp_c"], PackRegistry()) == set()


def test_non_dependency_edges_are_not_followed() -> None:
    v = graph(
        comp("cmp_a"),
        Function(id="fn_x", name="x"),
        comp("cmp_b"),
        edges=(link("part_of", "cmp_b", "cmp_a"), link("realises", "cmp_a", "fn_x")),
    )

    assert affected_by(v, ["cmp_a"], PackRegistry()) == set()


def test_cycles_terminate() -> None:
    v = graph(
        comp("cmp_a", "prt_a"),
        comp("cmp_b", "prt_b"),
        con("con_ab", "prt_a", "prt_b", "link"),
        edges=(link("depends_on", "cmp_a", "cmp_b"), link("depends_on", "cmp_b", "cmp_a")),
    )

    assert affected_by(v, [NodeChange("cmp_a", frozenset({"size"}))], walk_registry()) == {
        "cmp_b",
        "con_ab",
    }


def test_boundary_connections_affect_the_other_side_and_stop() -> None:
    v = row("loose")

    assert affected_by(v, ["cmp_c"], walk_registry()) == {"con_bc", "cmp_b", "cmp_doc"}
    # Coupled property names do not matter across a boundary.
    assert affected_by(v, [NodeChange("cmp_a", frozenset({"size"}))], walk_registry()) == {
        "con_ab",
        "cmp_b",
        "cmp_doc",
    }


def test_a_changed_connection_affects_both_ends_and_not_beyond() -> None:
    assert affected_by(row("loose"), ["con_bc"], walk_registry()) == {"cmp_b", "cmp_c", "cmp_doc"}


def test_coupled_connections_are_crossed_only_on_coupled_properties() -> None:
    v = row("link")
    registry = walk_registry()

    assert affected_by(v, [NodeChange("cmp_a", frozenset({"size"}))], registry) == {
        "con_ab",
        "cmp_b",
        "con_bc",
        "cmp_c",
        "cmp_doc",
    }
    # A plain ID means no port property changed: a coupled link is then a boundary.
    assert affected_by(v, ["cmp_a"], registry) == {"con_ab", "cmp_b", "cmp_doc"}
    assert affected_by(v, [NodeChange("cmp_a", frozenset({"colour"}))], registry) == {
        "con_ab",
        "cmp_b",
        "cmp_doc",
    }


def test_only_the_intersection_is_carried_forward() -> None:
    # a -link(size)- b -other(colour)- c: a's colour change must not reach c through b.
    registry = walk_registry()
    registry.for_pack("other").connection_type("paint", ["data"], "coupled", ["colour"])
    v = graph(
        comp("cmp_a", "prt_a"),
        comp("cmp_b", "prt_b1", "prt_b2"),
        comp("cmp_c", "prt_c"),
        con("con_ab", "prt_a", "prt_b1", "link"),
        con("con_bc", "prt_b2", "prt_c", "paint"),
    )

    result = impact(v, [NodeChange("cmp_a", frozenset({"size", "colour"}))], registry)

    assert result.changed == {"cmp_a": {"size", "colour"}, "cmp_b": {"size"}}
    assert result.affected == {"con_ab", "con_bc", "cmp_c"}


def test_affected_nodes_never_cross_connections() -> None:
    # b is reached through a dependency edge (affected); its coupled connection to c is not
    # crossed, because b did not change.
    v = graph(
        comp("cmp_a", "prt_a"),
        comp("cmp_b", "prt_b"),
        comp("cmp_c", "prt_c"),
        con("con_bc", "prt_b", "prt_c", "link"),
        edges=(link("depends_on", "cmp_b", "cmp_a"),),
    )

    assert affected_by(v, [NodeChange("cmp_a", frozenset({"size"}))], walk_registry()) == {"cmp_b"}


def test_coupled_nets_cross_to_every_other_member() -> None:
    v = graph(
        comp("cmp_a", "prt_a"),
        comp("cmp_b", "prt_b"),
        comp("cmp_c", "prt_c"),
        Net(id="net_bus", name="bus", net_type="bus", members=members("prt_a", "prt_b", "prt_c")),
    )

    result = impact(v, [NodeChange("cmp_a", frozenset({"size"}))], walk_registry())

    assert result.changed == {"cmp_a": {"size"}, "cmp_b": {"size"}, "cmp_c": {"size"}}
    assert result.affected == {"net_bus"}
    assert affected_by(v, ["cmp_a"], walk_registry()) == {"net_bus", "cmp_b", "cmp_c"}


def test_changed_and_unknown_nodes_are_not_reported() -> None:
    v = graph(comp("cmp_a"), comp("cmp_b"), edges=(link("depends_on", "cmp_b", "cmp_a"),))

    assert affected_by(v, ["cmp_a", "cmp_b", "cmp_missing"], PackRegistry()) == set()
    assert affected_by(v, [], PackRegistry()) == set()


# --- changes_between -----------------------------------------------------------------


def test_changes_between_reports_port_property_names(r1: ProjectVersion) -> None:
    board = r1.node("cmp_board")
    assert isinstance(board, Component)
    holes = tuple(
        p.model_copy(
            update={
                "properties": Parameters(
                    {**p.properties, **params(hole_diameter=q(2.7, "mm"), thread="M2.5")}
                )
            }
        )
        for p in board.ports
    )
    after = replace_node(r1, board.model_copy(update={"ports": holes, "name": "Board v2"}))
    after = after.model_copy(update={"nodes": (*after.nodes, Function(id="fn_new", name="new"))})

    changes = changes_between(r1, after)

    assert changes == [
        NodeChange("fn_new"),
        NodeChange(
            "cmp_board",
            changed_ports=FrozenDict({f"prt_board_hole_{i}": BOTH for i in range(1, 5)}),
        ),
    ]


def test_changes_between_counts_added_and_removed_ports_and_ignores_stamps(
    r1: ProjectVersion,
) -> None:
    lid = r1.node("cmp_lid")
    assert isinstance(lid, Component)
    fewer_ports = lid.model_copy(update={"ports": lid.ports[:-1], "updated_in": 99})
    restamped = lid.model_copy(update={"updated_in": 99})

    assert changes_between(r1, replace_node(r1, fewer_ports)) == [NodeChange("cmp_lid")]
    assert changes_between(r1, replace_node(r1, restamped)) == []
    removed = r1.model_copy(update={"nodes": tuple(n for n in r1.nodes if n.id != "tst_r1_fit")})
    assert changes_between(r1, removed) == [NodeChange("tst_r1_fit")]


# --- Reference products --------------------------------------------------------------

BOTH = frozenset({"hole_diameter", "thread"})

R1_THREAD_AFFECTED = {
    # Board to screw and screw to insert are fastened (coupled on thread): crossed.
    *(f"con_board_hole_{i}__screw_{i}_thread" for i in range(1, 5)),
    *(f"con_screw_{i}_thread__insert_{i}_thread" for i in range(1, 5)),
    *(f"cmp_screw_{i}" for i in range(1, 5)),
    *(f"cmp_insert_{i}" for i in range(1, 5)),
    # Insert body to base boss is a press fit (coupled on outer_diameter): affected only.
    *(f"con_insert_{i}_body__base_boss_{i}" for i in range(1, 5)),
    "cmp_base",
    # Dependents: the base's print process and the steps and test about these parts.
    "prc_print_base",
    "ins_r1_print",
    "ins_r1_inserts",
    "ins_r1_assemble",
    "tst_r1_fit",
}


def test_r1_board_thread_change(r1: ProjectVersion, registry: PackRegistry) -> None:
    board = r1.node("cmp_board")
    assert isinstance(board, Component)
    m25 = tuple(
        p.model_copy(
            update={
                "properties": Parameters(
                    {**p.properties, **params(hole_diameter=q(2.7, "mm"), thread="M2.5")}
                )
            }
        )
        for p in board.ports
    )
    # The change on its own leaves the screws mismatched, so build it leniently.
    after = replace_node(r1, board.model_copy(update={"ports": m25}))
    changes = changes_between(r1, after)

    result = impact(r1, changes, registry)

    assert changes == [
        NodeChange(
            "cmp_board",
            changed_ports=FrozenDict({f"prt_board_hole_{i}": BOTH for i in range(1, 5)}),
        )
    ]
    assert changes[0].changed_properties == BOTH
    assert affected_by(r1, changes, registry) == R1_THREAD_AFFECTED
    assert {k: set(v) for k, v in result.changed.items()} == {
        "cmp_board": {"hole_diameter", "thread"},
        **{f"cmp_screw_{i}": {"thread"} for i in range(1, 5)},
        **{f"cmp_insert_{i}": {"thread"} for i in range(1, 5)},
    }
    # The base is affected, but the walk does not cross its other connections.
    assert "cmp_base" in result.affected
    assert not {"con_lid_rim__base_rim", "cmp_lid", "prc_print_lid"} & result.affected


def test_r1_one_hole_thread_change_couples_only_through_that_hole(
    r1: ProjectVersion, registry: PackRegistry
) -> None:
    board = r1.node("cmp_board")
    assert isinstance(board, Component)
    m25 = port(
        "prt_board_hole_1",
        "mechanical.clearance_hole",
        hole_diameter=q(3.2, "mm"),
        thread="M2.5",
        x=q(3.5, "mm"),
        y=q(3.5, "mm"),
    )
    ports = tuple(m25 if p.id == m25.id else p for p in board.ports)
    changes = changes_between(r1, replace_node(r1, board.model_copy(update={"ports": ports})))

    result = impact(r1, changes, registry)

    assert changes == [
        NodeChange(
            "cmp_board", changed_ports=FrozenDict({"prt_board_hole_1": frozenset({"thread"})})
        )
    ]
    assert dict(result.changed) == {
        "cmp_board": {"thread"},
        "cmp_screw_1": {"thread"},
        "cmp_insert_1": {"thread"},
    }
    others = {f"cmp_screw_{i}" for i in (2, 3, 4)}
    assert others <= result.affected
    assert not {f"cmp_insert_{i}" for i in (2, 3, 4)} & (result.affected | result.changed.keys())
    # Without per-port detail the whole board counts as changed: all four screws couple.
    whole = impact(r1, [NodeChange("cmp_board", frozenset({"thread"}))], registry)
    assert others <= whole.changed.keys()


def test_node_change_properties_are_the_union_of_its_ports() -> None:
    change = NodeChange(
        "cmp_a", changed_ports=FrozenDict({"prt_a": frozenset({"x"}), "prt_b": frozenset({"y"})})
    )

    assert change.changed_properties == {"x", "y"}
    with pytest.raises(ValueError, match="union"):
        NodeChange("cmp_a", frozenset({"x"}), FrozenDict({"prt_a": frozenset({"y"})}))


# The TASK-0002 expectation, minus the web app and its HTTP connection: under v0.2 the
# firmware is only *affected* (through depends_on), and affected nodes do not cross
# connections (project-model.md, change impact rule 2). Agreed with the thinker; see the
# TASK-0003 report.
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
    # Firmware depends on the servo (and on the MCU).
    "cmp_firmware",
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


def test_r3_pan_servo_change(r3: ProjectVersion, registry: PackRegistry) -> None:
    affected = affected_by(r3, ["cmp_servo_pan"], registry)

    assert affected == R3_PAN_SERVO_AFFECTED
    assert not affected & {"cmp_web_app", "con_firmware_api__web_app_api"}
    assert not affected & R3_TILT_CHAIN
    assert r3.nodes_by_id().keys() >= R3_TILT_CHAIN


def test_affected_by_does_not_mutate_the_version(
    r3: ProjectVersion, registry: PackRegistry
) -> None:
    before = r3.model_dump_json()

    affected_by(r3, ["cmp_servo_pan", NodeChange("cmp_supply", frozenset({"voltage"}))], registry)

    assert r3.model_dump_json() == before


# --- Transmission chain --------------------------------------------------------------


def transmission(registry: PackRegistry) -> ProjectVersion:
    """motor shaft -> pulley 1 (bore) -> belt (pitch) -> pulley 2 -> carriage axle (bore)."""

    def pulley(n: int) -> Component:
        return Component(
            id=f"cmp_pulley_{n}",
            name=f"Pulley {n}",
            kind="purchased_part.pulley",
            ports=(
                port(f"prt_pulley_{n}_bore", "mechanical.bore", bore=q(5, "mm")),
                port(f"prt_pulley_{n}_teeth", "mechanical.belt_drive", pitch=q(2, "mm")),
            ),
        )

    nodes: list[Node] = [
        Component(
            id="cmp_motor",
            name="Motor",
            kind="purchased_part.motor",
            ports=(port("prt_motor_shaft", "mechanical.shaft", bore=q(5, "mm")),),
        ),
        pulley(1),
        Component(
            id="cmp_belt",
            name="Belt",
            kind="purchased_part.belt",
            ports=tuple(port(f"prt_belt_{n}", "mechanical.belt", pitch=q(2, "mm")) for n in (1, 2)),
        ),
        pulley(2),
        Component(
            id="cmp_carriage",
            name="Carriage",
            kind="carriage",
            ports=(port("prt_carriage_axle", "mechanical.shaft", bore=q(5, "mm")),),
        ),
        connection("prt_motor_shaft", "prt_pulley_1_bore", "mechanical.shaft_fit"),
        connection("prt_pulley_1_teeth", "prt_belt_1", "mechanical.belt_mesh"),
        connection("prt_belt_2", "prt_pulley_2_teeth", "mechanical.belt_mesh"),
        connection("prt_pulley_2_bore", "prt_carriage_axle", "mechanical.shaft_fit"),
    ]
    change_set = ChangeSet(
        id="cs_chain", author="user", summary="chain", operations=add_nodes(nodes, "chain")
    )
    return apply_all("chain", [change_set], registry)[-1]


def test_transmission_chain_belt_pitch_change(registry: PackRegistry) -> None:
    before = transmission(registry)
    belt = before.node("cmp_belt")
    assert isinstance(belt, Component)
    gt3 = belt.model_copy(
        update={
            "ports": tuple(
                p.model_copy(update={"properties": params(pitch=q(3, "mm"))}) for p in belt.ports
            )
        }
    )
    change_set = ChangeSet(
        id="cs_pitch",
        author="user",
        summary="GT3 belt",
        operations=(UpdateNode(node=gt3, reason="stronger belt"),),
    )
    after = apply_change_set(before, change_set, registry).version
    assert after is not None

    changes = changes_between(before, after)
    result = impact(before, changes, registry)

    assert changes == [
        NodeChange(
            "cmp_belt",
            changed_ports=FrozenDict(
                {"prt_belt_1": frozenset({"pitch"}), "prt_belt_2": frozenset({"pitch"})}
            ),
        )
    ]
    assert dict(result.changed) == {
        "cmp_belt": {"pitch"},
        "cmp_pulley_1": {"pitch"},
        "cmp_pulley_2": {"pitch"},
    }
    assert result.affected == {
        "cmp_motor",
        "cmp_carriage",
        *(c.id for c in before.connections()),
    }


# --- Artefact staleness --------------------------------------------------------------


def test_artefact_becomes_stale_when_an_input_is_updated(
    r2: ProjectVersion, registry: PackRegistry
) -> None:
    base = r2.node("cmp_enclosure_base")
    assert base is not None
    artefact = Artefact(
        id="art_base_3mf", name="Base print file", path="base.3mf", media_type="model/3mf"
    )
    generated = ChangeSet(
        id="cs_generate",
        author="pack",
        summary="Generate the base print file",
        operations=(
            AddNode(node=artefact, reason="generated"),
            AddEdge(
                edge=edge("generated_from", "art_base_3mf", base.id, input_version=r2.version),
                reason="provenance",
            ),
        ),
    )
    with_file = apply_change_set(r2, generated, registry).version
    assert with_file is not None
    assert not is_artefact_stale(with_file, "art_base_3mf")

    thicker = base.model_copy(update={"parameters": params(material="ASA", max_extent=q(90, "mm"))})
    updated = apply_change_set(
        with_file,
        ChangeSet(
            id="cs_material",
            author="user",
            summary="ASA",
            operations=(UpdateNode(node=thicker, reason="heat resistance"),),
        ),
        registry,
    ).version

    assert updated is not None
    assert is_artefact_stale(updated, "art_base_3mf")
    assert not is_artefact_stale(updated, "art_unknown")
    assert "art_base_3mf" in affected_by(with_file, ["cmp_enclosure_base"], registry)


def with_base_file(r2: ProjectVersion, registry: PackRegistry) -> ProjectVersion:
    """R2 plus a print file generated from the enclosure base at the current version."""
    artefact = Artefact(id="art_base", name="Base print file", path="b.3mf", media_type="model/3mf")
    result = apply_change_set(
        r2,
        ChangeSet(
            id="cs_generate",
            author="pack",
            summary="Generate",
            operations=(
                AddNode(node=artefact, reason="generated"),
                AddEdge(
                    edge=edge("generated_from", "art_base", "cmp_enclosure_base", r2.version),
                    reason="provenance",
                ),
            ),
        ),
        registry,
    )
    assert result.version is not None
    return result.version


def test_noop_updates_keep_artefacts_fresh(r2: ProjectVersion, registry: PackRegistry) -> None:
    version = with_base_file(r2, registry)
    base = version.node("cmp_enclosure_base")
    assert base is not None
    # Same content, even with different stamps: a no-op.
    same = UpdateNode(node=base.model_copy(update={"updated_in": 99}), reason="touch")

    only_noop = apply_change_set(
        version, ChangeSet(id="cs_touch", author="ai", summary="t", operations=(same,)), registry
    )

    assert only_noop.version is version  # no new version
    assert [(f.severity, f.code, f.node_ids) for f in only_noop.findings] == [
        ("info", "change.noop", ("cmp_enclosure_base",))
    ]
    assert not is_artefact_stale(version, "art_base")

    mixed = apply_change_set(
        version,
        ChangeSet(
            id="cs_mixed",
            author="ai",
            summary="m",
            operations=(same, AddNode(node=Function(id="fn_new", name="n"), reason="new")),
        ),
        registry,
    )

    assert mixed.version is not None
    assert mixed.version.version == version.version + 1
    kept = mixed.version.node("cmp_enclosure_base")
    assert kept is not None and kept.updated_in == base.updated_in
    assert [f.code for f in mixed.findings] == ["change.noop"]
    assert not is_artefact_stale(mixed.version, "art_base")
