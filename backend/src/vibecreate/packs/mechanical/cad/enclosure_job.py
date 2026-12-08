"""Enclosure job: runs only inside the CAD sandbox image, never in the back end.

Usage: ``python enclosure_job.py <inputs.json> <output folder>``

Reads the inputs written by ``vibecreate.packs.mechanical.enclosure.job`` (lengths in
millimetres, in the board frame: origin at a board corner, x along the board's length,
y along its width) and writes ``base.step``, ``base.stl``, ``lid.step``, ``lid.stl`` and
``manifest.json`` (per part: bounding box, volume, watertight, triangle count, computed
with trimesh from the STL, and the orientation of each file).

The base is an open box with a floor, walls and one boss per mounting hole; the lid is a
plate with a locating lip and the cutouts. Both are modelled in assembled orientation,
and STEP files are written that way. STL files are for the slicer, so they are written in
print orientation: flat face down on z = 0. The base already is; the lid is turned over
(180 degrees about x), so its plate is on the bed and the lip points up. A 180-degree
turn leaves the bounding box's sizes unchanged.
This file is shipped to the job as an input file; the back end never imports it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import trimesh
from build123d import Align, Box, Cylinder, Part, Pos, Rot, export_step, export_stl

MIN = (Align.MIN, Align.MIN, Align.MIN)
CENTER_XY = (Align.CENTER, Align.CENTER, Align.MIN)

LIP_HEIGHT = 3.0
"""Height of the lid's locating lip, which sits inside the base walls."""
LIP_GAP = 0.3
"""Gap between the lip and the base walls, per side."""
LIP_WIDTH_MAX = 1.6


def make_base(p: dict[str, Any]) -> Part:
    wall, clear = p["wall_mm"], p["clearance_mm"]
    inner_x = p["board_length_mm"] + 2 * clear
    inner_y = p["board_width_mm"] + 2 * clear
    floor = wall
    height = floor + p["inner_height_mm"]
    base = Pos(-clear - wall, -clear - wall, 0) * Box(
        inner_x + 2 * wall, inner_y + 2 * wall, height, align=MIN
    )
    base -= Pos(-clear, -clear, floor) * Box(inner_x, inner_y, height, align=MIN)
    for hole in p["holes"]:
        boss = Pos(hole["x_mm"], hole["y_mm"], floor - 0.01) * Cylinder(
            hole["boss_diameter_mm"] / 2, p["standoff_mm"] + 0.01, align=CENTER_XY
        )
        base += boss
    for hole in p["holes"]:
        # A blind hole for the insert, down to the floor.
        base -= Pos(hole["x_mm"], hole["y_mm"], floor) * Cylinder(
            hole["hole_diameter_mm"] / 2, p["standoff_mm"] + 0.01, align=CENTER_XY
        )
    return base


def make_lid(p: dict[str, Any]) -> Part:
    wall, clear, plate = p["wall_mm"], p["clearance_mm"], p["lid_thickness_mm"]
    inner_x = p["board_length_mm"] + 2 * clear
    inner_y = p["board_width_mm"] + 2 * clear
    lip_x, lip_y = inner_x - 2 * LIP_GAP, inner_y - 2 * LIP_GAP
    lip_w = min(wall, LIP_WIDTH_MAX)
    lid = Pos(-clear - wall, -clear - wall, LIP_HEIGHT) * Box(
        inner_x + 2 * wall, inner_y + 2 * wall, plate, align=MIN
    )
    lip = Pos(-clear + LIP_GAP, -clear + LIP_GAP, 0) * Box(lip_x, lip_y, LIP_HEIGHT, align=MIN)
    lip -= Pos(-clear + LIP_GAP + lip_w, -clear + LIP_GAP + lip_w, -0.01) * Box(
        lip_x - 2 * lip_w, lip_y - 2 * lip_w, LIP_HEIGHT + 0.02, align=MIN
    )
    lid += lip
    for cut in p["cutouts"]:
        lid -= Pos(cut["x_mm"], cut["y_mm"], LIP_HEIGHT - 0.01) * Box(
            cut["width_mm"], cut["height_mm"], plate + 0.02, align=CENTER_XY
        )
    return lid


PRINT_ROTATION = {"base": (0.0, 0.0, 0.0), "lid": (180.0, 0.0, 0.0)}
"""Rotation about x, y, z in degrees from assembled to print orientation, per part."""


def to_print(name: str, part: Part) -> Part:
    """``part`` turned into print orientation and moved down onto z = 0."""
    turned = Rot(*PRINT_ROTATION[name]) * part
    return Pos(0, 0, -turned.bounding_box().min.Z) * turned


def describe(stl: Path) -> dict[str, Any]:
    mesh = trimesh.load_mesh(stl)
    low, high = mesh.bounds
    return {
        "bounding_box_mm": [float(v) for v in high - low],
        "volume_mm3": float(mesh.volume),
        "watertight": bool(mesh.is_watertight),
        "triangle_count": len(mesh.faces),
    }


def main(inputs: Path, out: Path) -> None:
    params = json.loads(inputs.read_text())
    manifest: dict[str, Any] = {"parts": {}}
    for name, part in (("base", make_base(params)), ("lid", make_lid(params))):
        if not part.is_valid:
            raise SystemExit(f"{name}: generated solid is not valid")
        export_step(part, out / f"{name}.step")
        export_stl(to_print(name, part), out / f"{name}.stl", tolerance=0.01, angular_tolerance=0.2)
        manifest["parts"][name] = {
            **describe(out / f"{name}.stl"),
            "orientation": {"step": "assembly", "stl": "print"},
            "print_rotation_deg": list(PRINT_ROTATION[name]),
        }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
