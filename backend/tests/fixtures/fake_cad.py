"""A stand-in for the CAD job, for unit tests that run the enclosure generator without
Docker. It computes each part's bounding box from the job's ``inputs.json`` the way the
real script lays the parts out, and writes file contents that change with the inputs."""

from __future__ import annotations

import json
from collections.abc import Mapping

from vibecreate.core.jobs.runner import JobSpec

LIP_HEIGHT = 3.0  # as in packs/mechanical/cad/enclosure_job.py


def fake_cad(spec: JobSpec, *, watertight: bool = True) -> Mapping[str, bytes]:
    """Outputs of the enclosure job for ``spec``: STEP, STL and manifest per part."""
    p = json.loads(spec.inputs["inputs.json"])
    outer_x = p["board_length_mm"] + 2 * (p["clearance_mm"] + p["wall_mm"])
    outer_y = p["board_width_mm"] + 2 * (p["clearance_mm"] + p["wall_mm"])
    boxes = {
        "base": [outer_x, outer_y, p["wall_mm"] + p["inner_height_mm"]],
        "lid": [outer_x, outer_y, LIP_HEIGHT + p["lid_thickness_mm"]],
    }
    manifest = {
        "parts": {
            part: {
                "bounding_box_mm": box,
                "volume_mm3": box[0] * box[1] * box[2] / 4,
                "watertight": watertight,
                "triangle_count": 100,
                "orientation": {"step": "assembly", "stl": "print"},
                "print_rotation_deg": [180.0, 0.0, 0.0] if part == "lid" else [0.0, 0.0, 0.0],
            }
            for part, box in boxes.items()
        }
    }
    outputs = {"manifest.json": json.dumps(manifest).encode()}
    for part, box in boxes.items():
        for extension in ("step", "stl"):
            outputs[f"{part}.{extension}"] = f"{part}.{extension} {box} {p}".encode()
    return outputs


def leaky_cad(spec: JobSpec) -> Mapping[str, bytes]:
    """Like :func:`fake_cad`, but every mesh is reported not watertight."""
    return fake_cad(spec, watertight=False)
