"""R1: a custom enclosure for an existing board with a display and two buttons.

Built from an empty project through change sets only.
"""

from __future__ import annotations

from fixtures.builders import add_edges, add_nodes, apply_all, connection, edge, params, port, q
from vibecreate.core.model.changes import ChangeSet, UpdateNode
from vibecreate.core.model.edges import Edge
from vibecreate.core.model.nodes import (
    Component,
    Connection,
    Function,
    Instruction,
    Node,
    Process,
    Requirement,
    Subject,
    Test,
    ValueTarget,
)
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.registry import PackRegistry

PROJECT_ID = "r1_enclosure"
CORNERS = range(1, 5)
BUTTONS = range(1, 3)
PRINTER_PROFILE = "generic_bedslinger_220"

# Positions are in the board frame (origin at a board corner); cutouts by their centre.
HOLE_POSITIONS = {1: (3.5, 3.5), 2: (66.5, 3.5), 3: (3.5, 46.5), 4: (66.5, 46.5)}
WINDOW_POSITION = (35, 32)
BUTTON_POSITIONS = {1: (15, 12), 2: (55, 12)}

REQ_CLEARANCE = Requirement(
    id="req_clearance",
    name="Internal clearance",
    text="At least 2 mm clearance between the board and the enclosure walls.",
    target=ValueTarget(value=q(2, "mm"), comparison="ge"),
)


REQ_WALL = Requirement(
    id="req_wall",
    name="Wall thickness",
    text="Printed walls are at least 2 mm thick.",
    target=ValueTarget(value=q(2, "mm"), comparison="ge"),
)
REQ_BUILD_VOLUME = Requirement(
    id="req_build_volume",
    name="Fits printer build volume",
    text="Each printed part fits a 220 mm cube build volume.",
    target=ValueTarget(value=q(220, "mm"), comparison="le"),
)


def _requirements_and_functions() -> ChangeSet:
    nodes: list[Node] = [
        REQ_CLEARANCE,
        REQ_WALL,
        REQ_BUILD_VOLUME,
        Function(id="fn_hold_board", name="Hold board"),
        Function(id="fn_expose_display", name="Expose display"),
        Function(id="fn_expose_buttons", name="Expose buttons"),
    ]
    return ChangeSet(
        id="cs_r1_requirements",
        author="user",
        summary="Requirements and functions",
        operations=add_nodes(nodes, "captured from the user's description"),
    )


def _with_subject(requirement: Requirement, subject: Subject) -> UpdateNode:
    """Point a requirement at the value it is about, once that value's node exists."""
    return UpdateNode(
        node=requirement.model_copy(update={"subject": subject}),
        reason="the part now exists to evaluate it against",
    )


def _components() -> ChangeSet:
    nodes: list[Node] = [
        Component(
            id="cmp_board",
            name="Board",
            kind="mechanical.board",
            parameters=params(
                length=q(70, "mm"),
                width=q(50, "mm"),
                thickness=q(1.6, "mm"),
                component_height=q(12, "mm"),
            ),
            ports=[
                port(
                    f"prt_board_hole_{i}",
                    "mechanical.clearance_hole",
                    hole_diameter=q(3.2, "mm"),
                    thread="M3",
                    x=q(HOLE_POSITIONS[i][0], "mm"),
                    y=q(HOLE_POSITIONS[i][1], "mm"),
                )
                for i in CORNERS
            ],
        ),
        Component(
            id="cmp_display",
            name="Display",
            kind="purchased_part.display",
            ports=[
                port(
                    "prt_display_bezel",
                    "mechanical.panel_mount",
                    width=q(30, "mm"),
                    height=q(15, "mm"),
                )
            ],
        ),
        *(
            Component(
                id=f"cmp_button_{j}",
                name=f"Button {j}",
                kind="purchased_part.button",
                ports=[
                    port(
                        f"prt_button_{j}_cap",
                        "mechanical.panel_mount",
                        width=q(6, "mm"),
                        height=q(6, "mm"),
                    )
                ],
            )
            for j in BUTTONS
        ),
        Component(
            id="cmp_base",
            name="Printed base",
            kind="mechanical.printed_part",
            parameters=params(
                material="PLA",
                wall_thickness=q(2.4, "mm"),
                max_extent=q(110, "mm"),
                clearance=q(2, "mm"),
                standoff_height=q(5, "mm"),
            ),
            ports=[
                *(
                    port(f"prt_base_boss_{i}", "mechanical.insert_boss", outer_diameter=q(4, "mm"))
                    for i in CORNERS
                ),
                port("prt_base_rim", "mechanical.lid_joint"),
            ],
        ),
        Component(
            id="cmp_lid",
            name="Printed lid",
            kind="mechanical.printed_part",
            parameters=params(material="PLA", wall_thickness=q(2.4, "mm")),
            ports=[
                port(
                    "prt_lid_window",
                    "mechanical.panel_cutout",
                    width=q(31, "mm"),
                    height=q(16, "mm"),
                    x=q(WINDOW_POSITION[0], "mm"),
                    y=q(WINDOW_POSITION[1], "mm"),
                ),
                *(
                    port(
                        f"prt_lid_button_hole_{j}",
                        "mechanical.panel_cutout",
                        width=q(6.5, "mm"),
                        height=q(6.5, "mm"),
                        x=q(BUTTON_POSITIONS[j][0], "mm"),
                        y=q(BUTTON_POSITIONS[j][1], "mm"),
                    )
                    for j in BUTTONS
                ),
                port("prt_lid_rim", "mechanical.lid_joint"),
            ],
        ),
        *(
            Component(
                id=f"cmp_screw_{i}",
                name=f"M3 x 8 screw {i}",
                kind="mechanical.fastener",
                parameters=params(length=q(8, "mm")),
                ports=[port(f"prt_screw_{i}_thread", "mechanical.threaded_male", thread="M3")],
            )
            for i in CORNERS
        ),
        *(
            Component(
                id=f"cmp_insert_{i}",
                name=f"M3 heat-set insert {i}",
                kind="mechanical.insert",
                ports=[
                    port(f"prt_insert_{i}_thread", "mechanical.threaded_female", thread="M3"),
                    port(
                        f"prt_insert_{i}_body",
                        "mechanical.insert_body",
                        outer_diameter=q(4.6, "mm"),
                    ),
                ],
            )
            for i in CORNERS
        ),
    ]
    edges = [
        edge("realises", "cmp_base", "fn_hold_board"),
        edge("realises", "cmp_lid", "fn_expose_display"),
        edge("realises", "cmp_lid", "fn_expose_buttons"),
        *(
            edge("satisfies", part, req)
            for part in ("cmp_base", "cmp_lid")
            for req in ("req_clearance", "req_wall", "req_build_volume")
        ),
    ]
    return ChangeSet(
        id="cs_r1_components",
        author="ai",
        summary="Purchased and printed components",
        operations=add_nodes(nodes, "chosen to realise the functions")
        + add_edges(edges, "link components to what they realise and satisfy")
        + [
            _with_subject(REQ_CLEARANCE, Subject(node_id="cmp_base", parameter="clearance")),
            _with_subject(REQ_WALL, Subject(node_id="cmp_base", parameter="wall_thickness")),
            _with_subject(REQ_BUILD_VOLUME, Subject(node_id="cmp_base", parameter="max_extent")),
        ],
    )


def _connections() -> ChangeSet:
    nodes: list[Connection] = []
    for i in CORNERS:
        nodes += [
            connection(f"prt_board_hole_{i}", f"prt_screw_{i}_thread", "mechanical.fastened"),
            connection(f"prt_screw_{i}_thread", f"prt_insert_{i}_thread", "mechanical.fastened"),
            connection(f"prt_insert_{i}_body", f"prt_base_boss_{i}", "mechanical.press_fit"),
        ]
    nodes.append(connection("prt_display_bezel", "prt_lid_window", "mechanical.panel_mount"))
    nodes += [
        connection(f"prt_button_{j}_cap", f"prt_lid_button_hole_{j}", "mechanical.panel_mount")
        for j in BUTTONS
    ]
    nodes.append(connection("prt_lid_rim", "prt_base_rim", "mechanical.snap_fit"))
    return ChangeSet(
        id="cs_r1_connections",
        author="ai",
        summary="Mechanical connections",
        operations=add_nodes(nodes, "how the parts fit together"),
    )


def _processes_and_guide() -> ChangeSet:
    nodes: list[Node] = [
        Process(
            id=f"prc_print_{part}",
            name=f"Print {part}",
            kind="fdm.print",
            parameters=params(
                layer_height=q(0.2, "mm"), infill_percent=20, printer_profile=PRINTER_PROFILE
            ),
        )
        for part in ("base", "lid")
    ]
    nodes += [
        Instruction(id="ins_r1_print", name="Print", order=1, text="Print the base and the lid."),
        Instruction(
            id="ins_r1_inserts",
            name="Fit inserts",
            order=2,
            text="Press the four heat-set inserts into the base bosses with a soldering iron.",
        ),
        Instruction(
            id="ins_r1_assemble",
            name="Assemble",
            order=3,
            text="Screw the board onto the inserts, then snap the lid onto the base.",
        ),
        Test(
            id="tst_r1_fit",
            name="Fit check",
            text="The board sits on the bosses without touching the walls; the lid closes.",
        ),
    ]
    edges: list[Edge] = [
        edge("produces", "prc_print_base", "cmp_base"),
        edge("produces", "prc_print_lid", "cmp_lid"),
        edge("references", "ins_r1_print", "prc_print_base"),
        edge("references", "ins_r1_print", "prc_print_lid"),
        edge("references", "ins_r1_inserts", "cmp_base"),
        *(edge("references", "ins_r1_inserts", f"cmp_insert_{i}") for i in CORNERS),
        edge("references", "ins_r1_assemble", "cmp_board"),
        edge("references", "ins_r1_assemble", "cmp_lid"),
        *(edge("references", "ins_r1_assemble", f"cmp_screw_{i}") for i in CORNERS),
        edge("verifies", "tst_r1_fit", "req_clearance"),
        edge("references", "tst_r1_fit", "cmp_board"),
    ]
    return ChangeSet(
        id="cs_r1_guide",
        author="pack",
        summary="Print processes, build guide and test",
        operations=add_nodes(nodes, "make and assemble the parts")
        + add_edges(edges, "link steps to what they use"),
    )


CHANGE_SETS = (_requirements_and_functions, _components, _connections, _processes_and_guide)


def change_sets() -> list[ChangeSet]:
    """Return R1's change sets, in the order they are applied."""
    return [make() for make in CHANGE_SETS]


def build_r1(registry: PackRegistry) -> ProjectVersion:
    """Build R1 from an empty project and return the final version."""
    return apply_all(PROJECT_ID, change_sets(), registry)[-1]
