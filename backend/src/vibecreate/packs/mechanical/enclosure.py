"""The enclosure generator: a printed base and lid around a board, built with build123d.

``enclosure_inputs`` (the generator's ``read`` step) starts at the printed base and
follows the model:

- each insert boss on the base -> press fit -> insert -> fastened -> screw -> fastened ->
  a clearance hole on the board (the hole's position and thread, the insert's diameter);
- the base's lid joint -> snap fit -> the lid (its wall thickness and its panel cutouts).

It reads the board's size, thickness and component height, and the base's wall
thickness, clearance and standoff height. It records which nodes each part was made
from: the base from the base, the board and the hole chains; the lid from the lid, its
snap fit, the base (wall and clearance set its outer size) and the board (its size). So
a change to the lid leaves the base's files fresh. Anything missing is a finding. Nothing here is
specific to one product: any board with any number of holes and cutouts works.

The CAD itself runs in the sandbox (``cad/enclosure_job.py``); this module only builds
the job and turns its manifest into artefact drafts.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib import resources

from vibecreate.core.jobs.runner import JobResult, JobSpec
from vibecreate.core.model.frozen import FrozenDict
from vibecreate.core.model.nodes import Component, Connection, ParameterValue, Port
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.model.units import Quantity, ureg
from vibecreate.core.packs.generators import ArtefactDraft, GeneratorInputs, GeneratorSpec
from vibecreate.core.validation.findings import Finding, error
from vibecreate.packs.mechanical.kinds import (
    BOARD,
    CLEARANCE_HOLE,
    FASTENED,
    INSERT_BODY,
    INSERT_BOSS,
    LID_JOINT,
    PANEL_CUTOUT,
    PRESS_FIT,
    PRINTED_PART,
    SNAP_FIT,
    THREADED_FEMALE,
    THREADED_MALE,
)

NAME = "mechanical.enclosure"
CAD_IMAGE = "vibecreate-cad:latest"
SCRIPT = "enclosure_job.py"
PARTS = ("base", "lid")
MEDIA_TYPES = {"step": "model/step", "stl": "model/stl"}


@dataclass(frozen=True)
class MountingHole:
    """One board mounting hole and the boss that holds its insert."""

    port_id: str
    boss_port_id: str
    x: Quantity
    y: Quantity
    thread: str
    insert_outer_diameter: Quantity
    insert_hole_diameter: Quantity


@dataclass(frozen=True)
class Cutout:
    """A rectangular cutout in the lid, centred on (x, y)."""

    port_id: str
    x: Quantity
    y: Quantity
    width: Quantity
    height: Quantity


@dataclass(frozen=True)
class EnclosureInputs:
    """Everything the enclosure job needs, and every node it was read from."""

    base_id: str
    lid_id: str
    board_id: str
    board_length: Quantity
    board_width: Quantity
    board_thickness: Quantity
    component_height: Quantity
    wall_thickness: Quantity
    lid_thickness: Quantity
    clearance: Quantity
    standoff_height: Quantity
    holes: tuple[MountingHole, ...]
    cutouts: tuple[Cutout, ...]
    read: frozenset[str]
    base_read: frozenset[str]
    lid_read: frozenset[str]


class _Reader:
    """Walks the model from the base and collects findings for anything missing."""

    def __init__(self, version: ProjectVersion) -> None:
        self.nodes = version.nodes_by_id()
        self.owners = version.port_owners()
        self.links: dict[str, list[Connection]] = {}
        for connection in version.connections():
            for port_id in (connection.port_a, connection.port_b):
                self.links.setdefault(port_id, []).append(connection)
        self.findings: list[Finding] = []
        self.read: set[str] = set()

    def missing(self, what: str, node_id: str, port_id: str | None = None) -> None:
        self.findings.append(
            error(
                "mechanical.enclosure_input_missing",
                f"{NAME}: {what}",
                node_id,
                port_ids=(port_id,) if port_id else (),
            )
        )

    def value(self, node: Component, name: str) -> Quantity | None:
        """Read a length parameter of ``node``."""
        self.read.add(node.id)
        parameter = node.parameters.get(name)
        if parameter is None or not isinstance(parameter.value, Quantity):
            self.missing(f"{node.id} has no {name!r}", node.id)
            return None
        return parameter.value

    def prop(self, owner: Component, port: Port, name: str) -> Quantity | None:
        """Read a length property of a port."""
        self.read.add(owner.id)
        parameter = port.properties.get(name)
        if parameter is None or not isinstance(parameter.value, Quantity):
            self.missing(f"port {port.id} of {owner.id} has no {name!r}", owner.id, port.id)
            return None
        return parameter.value

    def across(
        self, port: Port, connection_type: str, port_type: str
    ) -> tuple[Component, Port] | None:
        """Follow a connection of ``connection_type`` from ``port`` to a ``port_type`` port."""
        for connection in self.links.get(port.id, []):
            if connection.connection_type != connection_type:
                continue
            other_id = connection.port_b if connection.port_a == port.id else connection.port_a
            owner = self.owners.get(other_id)
            other = owner.port(other_id) if owner else None
            if owner is not None and other is not None and other.port_type == port_type:
                self.read.update((connection.id, owner.id))
                return owner, other
        return None


def enclosure_inputs(version: ProjectVersion, enclosure_id: str) -> EnclosureInputs | list[Finding]:
    """Read the enclosure whose printed base is ``enclosure_id`` (see the module docstring)."""
    r = _Reader(version)
    base = r.nodes.get(enclosure_id)
    if not isinstance(base, Component) or base.kind != PRINTED_PART:
        return [
            error(
                "mechanical.enclosure_not_a_printed_part",
                f"{NAME}: {enclosure_id} is not a {PRINTED_PART} component",
                enclosure_id,
            )
        ]
    r.read.add(base.id)

    holes, boards = _holes(r, base)
    hole_chains = frozenset(r.read)
    lid = _lid(r, base)
    if len(boards) != 1:
        found = ", ".join(sorted(b.id for b in boards)) or "none"
        r.findings.append(
            error(
                "mechanical.enclosure_board_not_found",
                f"{NAME}: the bosses of {base.id} must hold exactly one {BOARD} (found {found})",
                base.id,
            )
        )
    wall = r.value(base, "wall_thickness")
    clearance = r.value(base, "clearance")
    standoff = r.value(base, "standoff_height")
    lid_thickness = r.value(lid, "wall_thickness") if lid else None
    cutouts = _cutouts(r, lid) if lid else ()
    board = boards[0] if len(boards) == 1 else None
    sizes = (
        [r.value(board, n) for n in ("length", "width", "thickness", "component_height")]
        if board
        else []
    )
    if r.findings:
        return r.findings
    assert board is not None and lid is not None
    assert wall and clearance and standoff and lid_thickness
    length, width, thickness, height = (s for s in sizes if s is not None)

    findings = _check_positions(base, lid, board, holes, cutouts, length, width, clearance)
    if findings:
        return findings
    shared = {base.id, board.id}
    return EnclosureInputs(
        base_id=base.id,
        lid_id=lid.id,
        board_id=board.id,
        board_length=length,
        board_width=width,
        board_thickness=thickness,
        component_height=height,
        wall_thickness=wall,
        lid_thickness=lid_thickness,
        clearance=clearance,
        standoff_height=standoff,
        holes=tuple(holes),
        cutouts=cutouts,
        read=frozenset(r.read),
        base_read=hole_chains | shared,
        lid_read=frozenset(r.read - hole_chains) | shared,
    )


def _holes(r: _Reader, base: Component) -> tuple[list[MountingHole], list[Component]]:
    holes: list[MountingHole] = []
    boards: dict[str, Component] = {}
    for boss in (p for p in base.ports if p.port_type == INSERT_BOSS):
        hole_diameter = r.prop(base, boss, "outer_diameter")
        insert_end = r.across(boss, PRESS_FIT, INSERT_BODY)
        if insert_end is None:
            r.missing(f"boss {boss.id} holds no insert", base.id, boss.id)
            continue
        insert, body = insert_end
        insert_diameter = r.prop(insert, body, "outer_diameter")
        thread_port = next((p for p in insert.ports if p.port_type == THREADED_FEMALE), None)
        screw_end = r.across(thread_port, FASTENED, THREADED_MALE) if thread_port else None
        hole_end = r.across(screw_end[1], FASTENED, CLEARANCE_HOLE) if screw_end else None
        if hole_end is None:
            r.missing(f"no screw fastens a board to insert {insert.id}", insert.id)
            continue
        board, hole = hole_end
        if board.kind != BOARD:
            r.missing(f"{board.id} holds {insert.id} but is not a {BOARD}", board.id)
            continue
        boards[board.id] = board
        x, y = r.prop(board, hole, "x"), r.prop(board, hole, "y")
        thread = hole.properties["thread"].value if "thread" in hole.properties else None
        if x and y and insert_diameter and hole_diameter and isinstance(thread, str):
            holes.append(
                MountingHole(
                    port_id=hole.id,
                    boss_port_id=boss.id,
                    x=x,
                    y=y,
                    thread=thread,
                    insert_outer_diameter=insert_diameter,
                    insert_hole_diameter=hole_diameter,
                )
            )
    return holes, list(boards.values())


def _lid(r: _Reader, base: Component) -> Component | None:
    for joint in (p for p in base.ports if p.port_type == LID_JOINT):
        end = r.across(joint, SNAP_FIT, LID_JOINT)
        if end is not None and end[0].kind == PRINTED_PART:
            return end[0]
    r.missing(f"no {PRINTED_PART} lid is snap-fitted to {base.id}", base.id)
    return None


def _cutouts(r: _Reader, lid: Component) -> tuple[Cutout, ...]:
    cutouts: list[Cutout] = []
    for port in (p for p in lid.ports if p.port_type == PANEL_CUTOUT):
        values = [r.prop(lid, port, n) for n in ("x", "y", "width", "height")]
        x, y, w, h = values
        if x and y and w and h:
            cutouts.append(Cutout(port_id=port.id, x=x, y=y, width=w, height=h))
    return tuple(cutouts)


def _mm(quantity: Quantity) -> float:
    return float(quantity.to_pint().to("mm").magnitude)


def _check_positions(
    base: Component,
    lid: Component,
    board: Component,
    holes: list[MountingHole],
    cutouts: tuple[Cutout, ...],
    length: Quantity,
    width: Quantity,
    clearance: Quantity,
) -> list[Finding]:
    """Holes must be on the board; cutouts inside the lid's inner area."""
    findings: list[Finding] = []
    size_x, size_y, gap = _mm(length), _mm(width), _mm(clearance)
    for hole in holes:
        if not (0 <= _mm(hole.x) <= size_x and 0 <= _mm(hole.y) <= size_y):
            findings.append(
                error(
                    "mechanical.hole_outside_board",
                    f"{NAME}: hole {hole.port_id} at ({hole.x}, {hole.y}) is off the board",
                    board.id,
                    port_ids=(hole.port_id,),
                )
            )
    for cut in cutouts:
        half_w, half_h = _mm(cut.width) / 2, _mm(cut.height) / 2
        x, y = _mm(cut.x), _mm(cut.y)
        if (
            x - half_w < -gap
            or x + half_w > size_x + gap
            or y - half_h < -gap
            or (y + half_h > size_y + gap)
        ):
            findings.append(
                error(
                    "mechanical.cutout_outside_lid",
                    f"{NAME}: cutout {cut.port_id} does not fit inside the walls of {base.id}",
                    lid.id,
                    port_ids=(cut.port_id,),
                )
            )
    return findings


def read(
    version: ProjectVersion, target_id: str
) -> GeneratorInputs[EnclosureInputs] | list[Finding]:
    """The generator's read step: :func:`enclosure_inputs` with its read set."""
    inputs = enclosure_inputs(version, target_id)
    if isinstance(inputs, list):
        return inputs
    return GeneratorInputs(values=inputs, read=inputs.read)


def job_parameters(inputs: EnclosureInputs) -> dict[str, object]:
    """The job's ``inputs.json``: lengths in millimetres, in the board frame."""
    wall = _mm(inputs.wall_thickness)
    return {
        "board_length_mm": _mm(inputs.board_length),
        "board_width_mm": _mm(inputs.board_width),
        "wall_mm": wall,
        "lid_thickness_mm": _mm(inputs.lid_thickness),
        "clearance_mm": _mm(inputs.clearance),
        "standoff_mm": _mm(inputs.standoff_height),
        "inner_height_mm": _mm(inputs.standoff_height)
        + _mm(inputs.board_thickness)
        + _mm(inputs.component_height)
        + _mm(inputs.clearance),
        "holes": [
            {
                "x_mm": _mm(h.x),
                "y_mm": _mm(h.y),
                "hole_diameter_mm": _mm(h.insert_hole_diameter),
                "boss_diameter_mm": _mm(h.insert_outer_diameter) + 2 * wall,
            }
            for h in inputs.holes
        ],
        "cutouts": [
            {
                "x_mm": _mm(c.x),
                "y_mm": _mm(c.y),
                "width_mm": _mm(c.width),
                "height_mm": _mm(c.height),
            }
            for c in inputs.cutouts
        ],
    }


def job(inputs: GeneratorInputs[EnclosureInputs]) -> JobSpec:
    """Run ``cad/enclosure_job.py`` in the CAD image."""
    script = resources.files("vibecreate.packs.mechanical").joinpath("cad", SCRIPT).read_bytes()
    parameters = json.dumps(job_parameters(inputs.values), indent=2, sort_keys=True)
    return JobSpec(
        image=CAD_IMAGE,
        command=("python", f"/in/{SCRIPT}", "/in/inputs.json", "/out"),
        inputs=FrozenDict({SCRIPT: script, "inputs.json": parameters.encode()}),
    )


def artefacts(inputs: GeneratorInputs[EnclosureInputs], result: JobResult) -> list[ArtefactDraft]:
    """STEP and STL per part, with the manifest's values (lengths and volume with units).

    Each file records its ``orientation`` from the manifest: STEP files are in assembly
    orientation, STL files in print orientation (see ``cad/enclosure_job.py``).
    """
    manifest = json.loads(result.outputs["manifest.json"])
    node_ids = {"base": inputs.values.base_id, "lid": inputs.values.lid_id}
    made_from = {"base": inputs.values.base_read, "lid": inputs.values.lid_read}
    drafts: list[ArtefactDraft] = []
    for part in PARTS:
        entry = manifest["parts"][part]
        x, y, z = (float(v) for v in entry["bounding_box_mm"])
        shape: dict[str, ParameterValue] = {
            "bounding_box_x": Quantity(value=x, unit="mm"),
            "bounding_box_y": Quantity(value=y, unit="mm"),
            "bounding_box_z": Quantity(value=z, unit="mm"),
            "volume": Quantity.model_validate(ureg.Quantity(float(entry["volume_mm3"]), "mm**3")),
        }
        mesh: dict[str, ParameterValue] = {
            "watertight": bool(entry["watertight"]),
            "triangle_count": int(entry["triangle_count"]),
        }
        for extension, values in (("step", shape), ("stl", {**shape, **mesh})):
            values = {**values, "orientation": str(entry["orientation"][extension])}
            drafts.append(
                ArtefactDraft(
                    file=f"{part}.{extension}",
                    media_type=MEDIA_TYPES[extension],
                    node_id=node_ids[part],
                    name=f"Enclosure {part} ({extension.upper()})",
                    values=FrozenDict(values),
                    inputs=made_from[part],
                )
            )
    return drafts


GENERATOR: GeneratorSpec[EnclosureInputs] = GeneratorSpec(
    read=read,
    job=job,
    artefacts=artefacts,
    description="A printed base and lid around a board, with bosses and lid cutouts",
)

__all__ = [
    "CAD_IMAGE",
    "GENERATOR",
    "NAME",
    "Cutout",
    "EnclosureInputs",
    "MountingHole",
    "enclosure_inputs",
]
