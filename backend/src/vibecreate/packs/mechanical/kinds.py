"""Mechanical component kinds, port types, connection types and compatibility rules.

Positions (``x``, ``y`` on mounting holes and panel cutouts) are in the board frame: the
origin is a corner of the board, x runs along its length and y along its width. Cutout
positions are the centre of the cutout.
"""

from __future__ import annotations

from vibecreate.core.model.nodes import Port
from vibecreate.core.model.units import Quantity
from vibecreate.core.packs.registry import ConnectionContext, PackRegistrar, PropertySpec
from vibecreate.core.validation.findings import Finding, error

BOARD = "mechanical.board"
PRINTED_PART = "mechanical.printed_part"
FASTENER = "mechanical.fastener"
INSERT = "mechanical.insert"

CLEARANCE_HOLE = "mechanical.clearance_hole"
THREADED_MALE = "mechanical.threaded_male"
THREADED_FEMALE = "mechanical.threaded_female"
INSERT_BODY = "mechanical.insert_body"
INSERT_BOSS = "mechanical.insert_boss"
PANEL_MOUNT = "mechanical.panel_mount"
PANEL_CUTOUT = "mechanical.panel_cutout"
LID_JOINT = "mechanical.lid_joint"

FASTENED = "mechanical.fastened"
PRESS_FIT = "mechanical.press_fit"
PANEL_MOUNTED = "mechanical.panel_mount"
SNAP_FIT = "mechanical.snap_fit"


def _length(description: str, required: bool = True) -> PropertySpec:
    return PropertySpec(
        kind="quantity", dimension="length", required=required, description=description
    )


STRING = PropertySpec(kind="string")
POSITION_X = _length("x position in the board frame", required=False)
POSITION_Y = _length("y position in the board frame", required=False)

COMPONENT_KINDS: dict[str, dict[str, PropertySpec]] = {
    BOARD: {
        "length": _length("board size along x", required=False),
        "width": _length("board size along y", required=False),
        "thickness": _length("board thickness", required=False),
        "component_height": _length(
            "height of the tallest part above the board's top face", required=False
        ),
    },
    PRINTED_PART: {
        "material": STRING,
        "wall_thickness": _length("wall (or plate) thickness", required=False),
        "max_extent": _length("largest dimension", required=False),
        "clearance": _length("gap between the board and the walls", required=False),
        "standoff_height": _length("height of mounting bosses above the floor", required=False),
    },
    FASTENER: {"length": _length("length under the head")},
    INSERT: {},
}

PORT_TYPES: dict[str, dict[str, PropertySpec]] = {
    CLEARANCE_HOLE: {
        "hole_diameter": _length("hole diameter"),
        "thread": STRING,
        "x": POSITION_X,
        "y": POSITION_Y,
    },
    THREADED_MALE: {"thread": STRING},
    THREADED_FEMALE: {"thread": STRING},
    INSERT_BODY: {"outer_diameter": _length("insert body diameter")},
    # Named like the insert's property: press fits are coupled on outer_diameter.
    INSERT_BOSS: {"outer_diameter": _length("diameter of the hole the insert goes into")},
    PANEL_MOUNT: {"width": _length("width"), "height": _length("height")},
    PANEL_CUTOUT: {
        "width": _length("cutout size along x"),
        "height": _length("cutout size along y"),
        "x": POSITION_X,
        "y": POSITION_Y,
    },
    LID_JOINT: {},
}

COUPLED_CONNECTION_TYPES: dict[str, str] = {FASTENED: "thread", PRESS_FIT: "outer_diameter"}
BOUNDARY_CONNECTION_TYPES: tuple[str, ...] = (PANEL_MOUNTED, SNAP_FIT)


def register_kinds(pack: PackRegistrar) -> None:
    """Register the component kinds, port and connection types and rules."""
    for kind, parameters in COMPONENT_KINDS.items():
        pack.component_kind(kind, parameters)
    for port_type, properties in PORT_TYPES.items():
        pack.port_type(port_type, "mechanical", properties)
    for name, coupled_on in COUPLED_CONNECTION_TYPES.items():
        pack.connection_type(name, ["mechanical"], "coupled", [coupled_on])
    for name in BOUNDARY_CONNECTION_TYPES:
        pack.connection_type(name, ["mechanical"])
    pack.compatibility_rule(THREADED_MALE, THREADED_FEMALE, same_thread)
    pack.compatibility_rule(CLEARANCE_HOLE, THREADED_MALE, same_thread)
    pack.compatibility_rule(CLEARANCE_HOLE, THREADED_MALE, clearance)
    pack.compatibility_rule(PANEL_CUTOUT, PANEL_MOUNT, cutout_size)


def quantity(port: Port, name: str) -> Quantity | None:
    """Return a port property if it is a quantity, else None."""
    parameter = port.properties.get(name)
    return parameter.value if parameter and isinstance(parameter.value, Quantity) else None


def nominal_diameter(thread: str) -> Quantity | None:
    """``"M3"`` -> 3 mm; None if the designation is not a metric thread."""
    try:
        return Quantity(value=float(thread.removeprefix("M")), unit="mm")
    except ValueError:
        return None


# --- Compatibility rules (port_a has the first registered port type) -------------------


def same_thread(ctx: ConnectionContext) -> list[Finding]:
    """Both sides name the same thread (an M3 screw into an M3 insert or M3 hole)."""
    a, b = (p.properties["thread"].value for p in (ctx.port_a, ctx.port_b))
    if a == b:
        return []
    return [error("mechanical.thread_mismatch", f"{a} thread does not fit {b}")]


def clearance(ctx: ConnectionContext) -> list[Finding]:
    """A clearance hole must be wider than the thread's nominal diameter."""
    hole = quantity(ctx.port_a, "hole_diameter")
    thread = ctx.port_b.properties["thread"].value
    nominal = nominal_diameter(str(thread))
    if hole is None or nominal is None or hole.to_pint() > nominal.to_pint():
        return []
    return [error("mechanical.no_clearance", f"{hole} hole for an {thread} thread")]


def cutout_size(ctx: ConnectionContext) -> list[Finding]:
    """A cutout must not be smaller than the part mounted through it."""
    findings: list[Finding] = []
    for name in ("width", "height"):
        cut, part = quantity(ctx.port_a, name), quantity(ctx.port_b, name)
        if cut and part and cut.to_pint() < part.to_pint():
            findings.append(
                error("mechanical.cutout_too_small", f"cutout {name} {cut} < part {part}")
            )
    return findings
