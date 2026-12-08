"""A second enclosure, unlike R1: a 100 x 60 mm board with three M2.5 holes and no
display, one cutout for a connector, printed on the small example printer.

It uses only the real mechanical and fdm packs, to show the enclosure generator works
without anything R1-specific (or from the fixture pack)."""

from __future__ import annotations

from fixtures.builders import add_edges, add_nodes, apply_all, connection, edge, params, port, q
from vibecreate.core.model.changes import ChangeSet
from vibecreate.core.model.nodes import Component, Connection, Node, Process
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.registry import PackRegistry

PROJECT_ID = "second_board"
HOLES = {1: (5.0, 5.0), 2: (95.0, 5.0), 3: (50.0, 55.0)}


def _parts() -> list[Node]:
    return [
        Component(
            id="cmp_board",
            name="Sensor board",
            kind="mechanical.board",
            parameters=params(
                length=q(100, "mm"),
                width=q(60, "mm"),
                thickness=q(1.2, "mm"),
                component_height=q(20, "mm"),
            ),
            ports=[
                port(
                    f"prt_board_hole_{i}",
                    "mechanical.clearance_hole",
                    hole_diameter=q(2.7, "mm"),
                    thread="M2.5",
                    x=q(x, "mm"),
                    y=q(y, "mm"),
                )
                for i, (x, y) in HOLES.items()
            ],
        ),
        Component(
            id="cmp_case",
            name="Case",
            kind="mechanical.printed_part",
            parameters=params(
                material="PETG",
                wall_thickness=q(2, "mm"),
                clearance=q(3, "mm"),
                standoff_height=q(4, "mm"),
            ),
            ports=[
                *(
                    port(
                        f"prt_case_boss_{i}", "mechanical.insert_boss", outer_diameter=q(3.2, "mm")
                    )
                    for i in HOLES
                ),
                port("prt_case_rim", "mechanical.lid_joint"),
            ],
        ),
        Component(
            id="cmp_cover",
            name="Cover",
            kind="mechanical.printed_part",
            parameters=params(material="PETG", wall_thickness=q(1.6, "mm")),
            ports=[
                port(
                    "prt_cover_connector",
                    "mechanical.panel_cutout",
                    width=q(12, "mm"),
                    height=q(8, "mm"),
                    x=q(50, "mm"),
                    y=q(30, "mm"),
                ),
                port("prt_cover_rim", "mechanical.lid_joint"),
            ],
        ),
        *(
            Component(
                id=f"cmp_screw_{i}",
                name=f"M2.5 x 6 screw {i}",
                kind="mechanical.fastener",
                parameters=params(length=q(6, "mm")),
                ports=[port(f"prt_screw_{i}", "mechanical.threaded_male", thread="M2.5")],
            )
            for i in HOLES
        ),
        *(
            Component(
                id=f"cmp_insert_{i}",
                name=f"M2.5 insert {i}",
                kind="mechanical.insert",
                ports=[
                    port(f"prt_insert_{i}_thread", "mechanical.threaded_female", thread="M2.5"),
                    port(
                        f"prt_insert_{i}_body",
                        "mechanical.insert_body",
                        outer_diameter=q(3.5, "mm"),
                    ),
                ],
            )
            for i in HOLES
        ),
        *(
            Process(
                id=f"prc_print_{part}",
                name=f"Print {part}",
                kind="fdm.print",
                parameters=params(printer_profile="generic_small_180"),
            )
            for part in ("case", "cover")
        ),
    ]


def _connections() -> list[Connection]:
    nodes: list[Connection] = []
    for i in HOLES:
        nodes += [
            connection(f"prt_board_hole_{i}", f"prt_screw_{i}", "mechanical.fastened"),
            connection(f"prt_screw_{i}", f"prt_insert_{i}_thread", "mechanical.fastened"),
            connection(f"prt_insert_{i}_body", f"prt_case_boss_{i}", "mechanical.press_fit"),
        ]
    nodes.append(connection("prt_cover_rim", "prt_case_rim", "mechanical.snap_fit"))
    return nodes


def change_sets() -> list[ChangeSet]:
    """The second board's change sets: parts and processes, then connections."""
    return [
        ChangeSet(
            id="cs_second_parts",
            author="user",
            summary="Board, case, cover, fasteners and print processes",
            operations=add_nodes(_parts(), "a second, different enclosure")
            + add_edges(
                [
                    edge("produces", "prc_print_case", "cmp_case"),
                    edge("produces", "prc_print_cover", "cmp_cover"),
                ],
                "what each print makes",
            ),
        ),
        ChangeSet(
            id="cs_second_connections",
            author="user",
            summary="How the parts fit together",
            operations=add_nodes(_connections(), "fasteners, inserts and the snap-fit cover"),
        ),
    ]


def build_second_board(registry: PackRegistry) -> ProjectVersion:
    """Build the second enclosure from an empty project and return the final version."""
    return apply_all(PROJECT_ID, change_sets(), registry)[-1]
