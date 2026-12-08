"""The mechanical pack: its rules and the enclosure generator (with the fake CAD job)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fixtures.builders import port, q
from fixtures.fake_cad import fake_cad
from fixtures.generation import artefacts, generate, update
from fixtures.second_board import build_second_board
from vibecreate.core.jobs.runner import FakeJobRunner
from vibecreate.core.model.dependencies import is_artefact_stale
from vibecreate.core.model.nodes import Artefact, Component, Parameter
from vibecreate.core.model.project import ProjectVersion, validate
from vibecreate.core.packs.generators import GeneratorInputs
from vibecreate.core.packs.registry import PackRegistry
from vibecreate.core.storage import LocalArtefactStore
from vibecreate.core.validation.findings import Finding
from vibecreate.packs import fdm, mechanical
from vibecreate.packs.mechanical import enclosure
from vibecreate.packs.mechanical.enclosure import EnclosureInputs, enclosure_inputs

CAD_SCRIPT = Path(enclosure.__file__).parent / "cad" / "enclosure_job.py"


@pytest.fixture
def store(tmp_path: Path) -> LocalArtefactStore:
    return LocalArtefactStore(tmp_path / "artefacts")


@pytest.fixture
def real_packs() -> PackRegistry:
    """Only the real mechanical and fdm packs: no fixture pack."""
    registry = PackRegistry(strict=True)
    mechanical.register(registry.for_pack(mechanical.PACK))
    fdm.register(registry.for_pack(fdm.PACK))
    return registry


def inputs_of(version: ProjectVersion, target: str = "cmp_base") -> EnclosureInputs:
    inputs = enclosure_inputs(version, target)
    assert isinstance(inputs, EnclosureInputs), inputs
    return inputs


def codes(findings: EnclosureInputs | list[Finding]) -> list[tuple[str, tuple[str, ...]]]:
    assert isinstance(findings, list)
    return [(f.code, (*f.node_ids, *f.port_ids)) for f in findings]


def component(version: ProjectVersion, node_id: str) -> Component:
    node = version.node(node_id)
    assert isinstance(node, Component)
    return node


# --- Registration ----------------------------------------------------------------------


def test_registers_the_enclosure_kinds_and_generator(real_packs: PackRegistry) -> None:
    for kind in ("board", "printed_part", "fastener", "insert"):
        spec = real_packs.component_kind(f"mechanical.{kind}")
        assert spec is not None and spec.pack == "mechanical"
    fastened = real_packs.connection_type("mechanical.fastened")
    press_fit = real_packs.connection_type("mechanical.press_fit")
    assert fastened is not None and fastened.coupled_properties == {"thread"}
    assert press_fit is not None and press_fit.coupled_properties == {"outer_diameter"}
    generator = real_packs.generator("mechanical.enclosure")
    assert generator is not None and generator.pack == "mechanical"


def test_clearance_and_cutout_rules(r1: ProjectVersion, registry: PackRegistry) -> None:
    board, lid = component(r1, "cmp_board"), component(r1, "cmp_lid")
    tight = port(
        "prt_board_hole_1",
        "mechanical.clearance_hole",
        hole_diameter=q(3, "mm"),
        thread="M3",
        x=q(3.5, "mm"),
        y=q(3.5, "mm"),
    )
    small = port("prt_lid_window", "mechanical.panel_cutout", width=q(29, "mm"), height=q(16, "mm"))
    board = board.model_copy(
        update={"ports": [tight if p.id == tight.id else p for p in board.ports]}
    )
    lid = lid.model_copy(update={"ports": [small if p.id == small.id else p for p in lid.ports]})
    version = r1.model_copy(
        update={"nodes": [{"cmp_board": board, "cmp_lid": lid}.get(n.id, n) for n in r1.nodes]}
    )

    assert sorted(f.code for f in validate(version, registry)) == [
        "mechanical.cutout_too_small",
        "mechanical.no_clearance",
    ]


# --- Reading the model -----------------------------------------------------------------


def test_reads_r1(r1: ProjectVersion) -> None:
    inputs = inputs_of(r1)

    assert (inputs.base_id, inputs.lid_id, inputs.board_id) == ("cmp_base", "cmp_lid", "cmp_board")
    assert (inputs.board_length, inputs.board_width) == (q(70, "mm"), q(50, "mm"))
    assert (inputs.board_thickness, inputs.component_height) == (q(1.6, "mm"), q(12, "mm"))
    assert (inputs.wall_thickness, inputs.lid_thickness) == (q(2.4, "mm"), q(2.4, "mm"))
    assert (inputs.clearance, inputs.standoff_height) == (q(2, "mm"), q(5, "mm"))
    assert [(h.port_id, h.x, h.y, h.thread) for h in inputs.holes] == [
        ("prt_board_hole_1", q(3.5, "mm"), q(3.5, "mm"), "M3"),
        ("prt_board_hole_2", q(66.5, "mm"), q(3.5, "mm"), "M3"),
        ("prt_board_hole_3", q(3.5, "mm"), q(46.5, "mm"), "M3"),
        ("prt_board_hole_4", q(66.5, "mm"), q(46.5, "mm"), "M3"),
    ]
    assert {(h.insert_outer_diameter, h.insert_hole_diameter) for h in inputs.holes} == {
        (q(4.6, "mm"), q(4, "mm"))
    }
    assert [(c.port_id, c.width, c.height) for c in inputs.cutouts] == [
        ("prt_lid_window", q(31, "mm"), q(16, "mm")),
        ("prt_lid_button_hole_1", q(6.5, "mm"), q(6.5, "mm")),
        ("prt_lid_button_hole_2", q(6.5, "mm"), q(6.5, "mm")),
    ]
    # Everything that was read, and nothing else (no display, buttons or requirements).
    hole_chains = {
        *(f"cmp_{p}_{i}" for p in ("insert", "screw") for i in range(1, 5)),
        *(f"con_insert_{i}_body__base_boss_{i}" for i in range(1, 5)),
        *(f"con_screw_{i}_thread__insert_{i}_thread" for i in range(1, 5)),
        *(f"con_board_hole_{i}__screw_{i}_thread" for i in range(1, 5)),
    }
    assert inputs.read == {
        "cmp_base",
        "cmp_lid",
        "cmp_board",
        "con_lid_rim__base_rim",
        *hole_chains,
    }
    # Each part's own inputs: the base never reads the lid; the lid never reads the holes.
    assert inputs.base_read == {"cmp_base", "cmp_board", *hole_chains}
    assert inputs.lid_read == {"cmp_lid", "con_lid_rim__base_rim", "cmp_base", "cmp_board"}


def test_reads_a_different_board_with_three_holes_and_no_display(
    real_packs: PackRegistry,
) -> None:
    second = build_second_board(real_packs)

    inputs = inputs_of(second, "cmp_case")

    assert (inputs.base_id, inputs.lid_id, inputs.board_id) == (
        "cmp_case",
        "cmp_cover",
        "cmp_board",
    )
    assert [(h.x, h.y, h.thread) for h in inputs.holes] == [
        (q(5, "mm"), q(5, "mm"), "M2.5"),
        (q(95, "mm"), q(5, "mm"), "M2.5"),
        (q(50, "mm"), q(55, "mm"), "M2.5"),
    ]
    assert [c.port_id for c in inputs.cutouts] == ["prt_cover_connector"]
    assert inputs.lid_thickness == q(1.6, "mm")


def test_the_generator_has_no_r1_specific_code() -> None:
    source = Path(enclosure.__file__).read_text() + CAD_SCRIPT.read_text()

    for r1_term in ("cmp_", "prt_", "r1", "R1", "display", "button"):
        assert r1_term not in source, r1_term


def test_missing_values_are_findings(r1: ProjectVersion, registry: PackRegistry) -> None:
    base, board = component(r1, "cmp_base"), component(r1, "cmp_board")
    base = base.model_copy(
        update={"parameters": {k: v for k, v in base.parameters.items() if k != "clearance"}}
    )
    hole = board.ports[0]
    board = board.model_copy(
        update={
            "parameters": {k: v for k, v in board.parameters.items() if k != "thickness"},
            "ports": [
                hole.model_copy(
                    update={"properties": {k: v for k, v in hole.properties.items() if k != "x"}}
                ),
                *board.ports[1:],
            ],
        }
    )
    version = r1.model_copy(
        update={"nodes": [{"cmp_base": base, "cmp_board": board}.get(n.id, n) for n in r1.nodes]}
    )

    assert codes(enclosure_inputs(version, "cmp_base")) == [
        ("mechanical.enclosure_input_missing", ("cmp_board", "prt_board_hole_1")),
        ("mechanical.enclosure_input_missing", ("cmp_base",)),
        ("mechanical.enclosure_input_missing", ("cmp_board",)),
    ]


def test_the_target_must_be_a_printed_part_with_a_lid_and_one_board(r1: ProjectVersion) -> None:
    assert codes(enclosure_inputs(r1, "cmp_board")) == [
        ("mechanical.enclosure_not_a_printed_part", ("cmp_board",))
    ]
    # Started from the lid: it holds no board, and has no clearance or standoff height.
    assert codes(enclosure_inputs(r1, "cmp_lid")) == [
        ("mechanical.enclosure_board_not_found", ("cmp_lid",)),
        ("mechanical.enclosure_input_missing", ("cmp_lid",)),
        ("mechanical.enclosure_input_missing", ("cmp_lid",)),
    ]


def test_holes_and_cutouts_must_fit(r1: ProjectVersion, registry: PackRegistry) -> None:
    version = update(r1, registry, "cmp_board", length=q(60, "mm"))  # holes at x = 66.5
    lid = component(version, "cmp_lid")
    window = lid.ports[0]
    moved = window.model_copy(
        update={"properties": {**window.properties, "y": Parameter(value=q(48, "mm"))}}
    )
    version = version.model_copy(
        update={
            "nodes": [
                lid.model_copy(update={"ports": [moved, *lid.ports[1:]]})
                if n.id == "cmp_lid"
                else n
                for n in version.nodes
            ]
        }
    )

    assert codes(enclosure_inputs(version, "cmp_base")) == [
        ("mechanical.hole_outside_board", ("cmp_board", "prt_board_hole_2")),
        ("mechanical.hole_outside_board", ("cmp_board", "prt_board_hole_4")),
        ("mechanical.cutout_outside_lid", ("cmp_lid", "prt_lid_window")),
    ]


# --- The job ---------------------------------------------------------------------------


def test_job_runs_the_script_in_the_cad_image(r1: ProjectVersion) -> None:
    inputs = inputs_of(r1)

    spec = enclosure.job(GeneratorInputs(values=inputs, read=inputs.read))

    assert spec.image == "vibecreate-cad:latest"
    assert spec.command == ("python", "/in/enclosure_job.py", "/in/inputs.json", "/out")
    assert spec.inputs["enclosure_job.py"] == CAD_SCRIPT.read_bytes()
    parameters = json.loads(spec.inputs["inputs.json"])
    assert parameters["board_length_mm"] == 70
    assert parameters["wall_mm"] == 2.4
    assert parameters["inner_height_mm"] == pytest.approx(5 + 1.6 + 12 + 2)
    assert parameters["holes"][0] == {
        "x_mm": 3.5,
        "y_mm": 3.5,
        "hole_diameter_mm": 4,
        "boss_diameter_mm": pytest.approx(4.6 + 2 * 2.4),
    }
    assert parameters["cutouts"][0] == {"x_mm": 35, "y_mm": 32, "width_mm": 31, "height_mm": 16}


def test_units_are_converted_to_millimetres(r1: ProjectVersion, registry: PackRegistry) -> None:
    version = update(r1, registry, "cmp_board", length=q(7, "cm"), component_height=q(0.5, "in"))

    parameters = enclosure.job_parameters(inputs_of(version))

    assert parameters["board_length_mm"] == pytest.approx(70)
    assert parameters["inner_height_mm"] == pytest.approx(5 + 1.6 + 12.7 + 2)


def test_generates_r1_through_a_change_set(
    r1: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    result = generate(r1, registry, FakeJobRunner(fake_cad), store)

    assert result.version is not None
    assert result.findings == ()
    found = artefacts(result.version)
    assert sorted(found) == [
        "cmp_base/base.step",
        "cmp_base/base.stl",
        "cmp_lid/lid.step",
        "cmp_lid/lid.stl",
    ]
    stl = found["cmp_base/base.stl"]
    assert stl.media_type == "model/stl"
    assert found["cmp_base/base.step"].media_type == "model/step"
    values = {k: v.value for k, v in stl.parameters.items()}
    assert values["bounding_box_x"] == q(70 + 2 * (2 + 2.4), "mm")
    assert values["bounding_box_z"] == q(2.4 + 5 + 1.6 + 12 + 2, "mm")
    assert values["watertight"] is True
    assert values["triangle_count"] == 100
    assert "watertight" not in found["cmp_base/base.step"].parameters
    assert {key: a.parameters["orientation"].value for key, a in found.items()} == {
        "cmp_base/base.step": "assembly",
        "cmp_base/base.stl": "print",
        "cmp_lid/lid.step": "assembly",
        "cmp_lid/lid.stl": "print",
    }
    assert store.get(stl.path)  # stored
    assert not any(is_artefact_stale(result.version, a.id) for a in found.values())


def test_generates_the_second_board(real_packs: PackRegistry, store: LocalArtefactStore) -> None:
    second = build_second_board(real_packs)

    result = generate(second, real_packs, FakeJobRunner(fake_cad), store, "cmp_case")

    assert result.version is not None and result.findings == ()
    assert sorted(artefacts(result.version)) == [
        "cmp_case/base.step",
        "cmp_case/base.stl",
        "cmp_cover/lid.step",
        "cmp_cover/lid.stl",
    ]


def test_changing_the_wall_makes_artefacts_stale_and_regenerating_fixes_it(
    r1: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    runner = FakeJobRunner(fake_cad)
    generated = generate(r1, registry, runner, store).version
    assert generated is not None
    before = {key: a.parameters["sha256"].value for key, a in artefacts(generated).items()}

    thicker = update(generated, registry, "cmp_base", wall_thickness=q(3, "mm"))
    assert all(is_artefact_stale(thicker, a.id) for a in artefacts(thicker).values())

    regenerated = generate(thicker, registry, runner, store).version
    assert regenerated is not None
    after = artefacts(regenerated)
    for key, artefact in after.items():
        assert artefact.parameters["sha256"].value != before[key], key
        assert not is_artefact_stale(regenerated, artefact.id), key
    assert after["cmp_base/base.stl"].parameters["bounding_box_x"].value == q(80, "mm")
    assert validate(regenerated, registry) == []
    assert len(runner.specs) == 2


def test_changing_only_the_lid_leaves_the_base_files_fresh(
    r1: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    generated = generate(r1, registry, FakeJobRunner(fake_cad), store).version
    assert generated is not None

    thicker_lid = update(generated, registry, "cmp_lid", wall_thickness=q(3, "mm"))

    stale = {
        key for key, a in artefacts(thicker_lid).items() if is_artefact_stale(thicker_lid, a.id)
    }
    assert stale == {"cmp_lid/lid.step", "cmp_lid/lid.stl"}


def test_artefact_ids_are_stable(
    r1: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    generated = generate(r1, registry, FakeJobRunner(fake_cad), store).version
    assert generated is not None

    assert sorted(a.id for a in generated.nodes if isinstance(a, Artefact)) == [
        "art_mechanical_enclosure__cmp_base__base_step",
        "art_mechanical_enclosure__cmp_base__base_stl",
        "art_mechanical_enclosure__cmp_lid__lid_step",
        "art_mechanical_enclosure__cmp_lid__lid_stl",
    ]
