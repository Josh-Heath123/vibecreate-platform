"""The fdm pack: printer profiles and the printability validator."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fixtures import fixture_pack
from fixtures.builders import q
from fixtures.fake_cad import fake_cad, leaky_cad
from fixtures.generation import artefacts, generate, update, use_profile
from fixtures.r1_enclosure import build_r1
from fixtures.wiring import apply_update
from vibecreate.core.jobs.runner import FakeJobRunner
from vibecreate.core.model.nodes import Parameter, Process
from vibecreate.core.model.project import ProjectVersion, validate
from vibecreate.core.packs.registry import PackRegistry
from vibecreate.core.storage import LocalArtefactStore
from vibecreate.packs.fdm import DEFAULT_PROFILE, load_profiles
from vibecreate.packs.fdm.printability import fits

SMALL = "generic_small_180"


@pytest.fixture
def store(tmp_path: Path) -> LocalArtefactStore:
    return LocalArtefactStore(tmp_path / "artefacts")


def mm(value: float) -> dict[str, object]:
    return {"value": value, "unit": "mm"}


def write_profile(folder: Path, name: str, x: float, nozzle: float = 0.4) -> None:
    folder.mkdir(exist_ok=True)
    (folder / f"{name}.json").write_text(
        json.dumps(
            {
                "name": name,
                "build_volume": {"x": mm(x), "y": mm(x), "z": mm(x)},
                "nozzle_diameter": mm(nozzle),
                "layer_height": mm(0.2),
            }
        )
    )


# --- Profiles --------------------------------------------------------------------------


def test_bundled_profiles() -> None:
    profiles = load_profiles()

    assert sorted(profiles) == [DEFAULT_PROFILE, SMALL]
    default = profiles[DEFAULT_PROFILE].build_volume
    assert (default.x, default.y, default.z) == (q(220, "mm"), q(220, "mm"), q(250, "mm"))
    small = profiles[SMALL].build_volume
    assert (small.x, small.y, small.z) == (q(180, "mm"), q(180, "mm"), q(180, "mm"))
    assert profiles[SMALL].nozzle_diameter == q(0.4, "mm")


def test_user_profiles_are_added_and_override_bundled_ones(tmp_path: Path) -> None:
    write_profile(tmp_path, "my_printer", 300)
    write_profile(tmp_path, SMALL, 150)

    profiles = load_profiles(tmp_path)

    assert sorted(profiles) == [DEFAULT_PROFILE, SMALL, "my_printer"]
    assert profiles[SMALL].build_volume.x == q(150, "mm")
    assert sorted(load_profiles(tmp_path, include_bundled=False)) == [SMALL, "my_printer"]


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        '{"name": "x"}',
        json.dumps(
            {
                "name": "volts",
                "build_volume": {axis: {"value": 1, "unit": "V"} for axis in ("x", "y", "z")},
                "nozzle_diameter": {"value": 0.4, "unit": "mm"},
                "layer_height": {"value": 0.2, "unit": "mm"},
            }
        ),
    ],
)
def test_an_invalid_profile_names_its_file(tmp_path: Path, content: str) -> None:
    (tmp_path / "broken.json").write_text(content)

    with pytest.raises(ValueError, match=r"invalid printer profile .*broken\.json"):
        load_profiles(tmp_path)


@pytest.mark.parametrize(
    ("box", "volume", "expected"),
    [
        ((100, 100, 100), (180, 180, 180), True),
        ((180, 180, 180), (180, 180, 180), True),
        ((250, 100, 50), (220, 220, 250), True),  # stood on its end
        ((230, 230, 10), (220, 220, 250), False),
        ((181, 10, 10), (180, 180, 180), False),
    ],
)
def test_fits_in_any_axis_aligned_orientation(
    box: tuple[float, float, float], volume: tuple[float, float, float], expected: bool
) -> None:
    assert fits(box, volume) is expected


# --- Validator -------------------------------------------------------------------------


def test_r1_on_the_default_profile_has_no_findings(
    r1: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    result = generate(r1, registry, FakeJobRunner(fake_cad), store)

    assert result.version is not None
    assert validate(result.version, registry) == []


def test_small_printer_with_an_enlarged_board_exceeds_the_build_volume(
    r1: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    version = use_profile(r1, registry, SMALL)
    version = update(version, registry, "cmp_board", length=q(190, "mm"))
    change = generate(version, registry, FakeJobRunner(fake_cad), store)

    assert not change.ok
    found = [(f.code, f.node_ids) for f in change.new_errors]
    assert found == [
        (
            "fdm.exceeds_build_volume",
            ("art_mechanical_enclosure__cmp_base__base_step", "prc_print_base"),
        ),
        (
            "fdm.exceeds_build_volume",
            ("art_mechanical_enclosure__cmp_base__base_stl", "prc_print_base"),
        ),
        (
            "fdm.exceeds_build_volume",
            ("art_mechanical_enclosure__cmp_lid__lid_step", "prc_print_lid"),
        ),
        (
            "fdm.exceeds_build_volume",
            ("art_mechanical_enclosure__cmp_lid__lid_stl", "prc_print_lid"),
        ),
    ]
    assert "198.8 x 58.8 x 23.0 mm" in change.new_errors[1].message
    assert "Generic small printer" in change.new_errors[1].message


def test_the_same_enlarged_board_fits_the_default_profile(
    r1: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    version = update(r1, registry, "cmp_board", length=q(190, "mm"))

    assert generate(version, registry, FakeJobRunner(fake_cad), store).ok


def test_a_mesh_that_is_not_watertight_is_an_error(
    r1: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    change = generate(r1, registry, FakeJobRunner(leaky_cad), store)

    assert not change.ok
    # Only the STL artefacts are meshes; STEP files record no watertight value.
    assert [(f.code, f.node_ids) for f in change.new_errors] == [
        ("fdm.mesh_not_watertight", ("art_mechanical_enclosure__cmp_base__base_stl",)),
        ("fdm.mesh_not_watertight", ("art_mechanical_enclosure__cmp_lid__lid_stl",)),
    ]


def test_a_wall_thinner_than_two_nozzles_is_a_warning(
    r1: ProjectVersion, registry: PackRegistry
) -> None:
    version = update(r1, registry, "cmp_lid", wall_thickness=q(0.7, "mm"))

    assert [(f.severity, f.code, f.node_ids) for f in validate(version, registry)] == [
        ("warning", "fdm.wall_too_thin", ("cmp_lid", "prc_print_lid"))
    ]


def test_wall_thickness_is_checked_against_the_nozzle_of_the_chosen_profile(
    tmp_path: Path,
) -> None:
    write_profile(tmp_path, "wide_nozzle", 200, nozzle=1.4)
    registry = PackRegistry(strict=True)
    fixture_pack.register_all(registry, load_profiles(tmp_path))
    r1 = build_r1(registry)

    version = use_profile(r1, registry, "wide_nozzle")

    assert {f.code for f in validate(version, registry)} == {"fdm.wall_too_thin"}


def test_unknown_and_missing_profiles(r1: ProjectVersion, registry: PackRegistry) -> None:
    process = r1.node("prc_print_lid")
    assert process is not None
    unnamed = process.model_copy(update={"parameters": {}})
    version = r1.model_copy(
        update={"nodes": [unnamed if n.id == process.id else n for n in r1.nodes]}
    )
    version = version.model_copy(
        update={
            "nodes": [
                n.model_copy(update={"parameters": {"printer_profile": Parameter(value="nope")}})
                if n.id == "prc_print_base"
                else n
                for n in version.nodes
            ]
        }
    )

    findings = validate(version, registry)

    assert [(f.severity, f.code, f.node_ids) for f in findings] == [
        ("error", "process.missing_value", ("prc_print_lid",)),
        ("error", "fdm.unknown_profile", ("prc_print_base",)),
    ]
    assert "known: generic_bedslinger_220, generic_small_180" in findings[1].message


def test_a_print_process_without_a_profile_is_rejected_by_its_parameter_spec(
    r1: ProjectVersion, registry: PackRegistry
) -> None:
    process = r1.node("prc_print_lid")
    assert isinstance(process, Process)
    spec = registry.process_kind("fdm.print")
    assert spec is not None and spec.parameters["printer_profile"].required
    unnamed = process.model_copy(
        update={
            "parameters": {k: v for k, v in process.parameters.items() if k != "printer_profile"}
        }
    )

    result = apply_update(r1, registry, unnamed)

    assert [(f.code, f.node_ids) for f in result.new_errors] == [
        ("process.missing_value", ("prc_print_lid",))
    ]
    wrong_type = process.model_copy(
        update={"parameters": {**process.parameters, "layer_height": Parameter(value=0.2)}}
    )
    assert [f.code for f in apply_update(r1, registry, wrong_type).new_errors] == [
        "process.value_type"
    ]


def test_artefacts_of_parts_not_printed_are_not_checked(
    r1: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    generated = generate(r1, registry, FakeJobRunner(leaky_cad), store)
    assert generated.version is None
    # Without the print processes the same leaky meshes are not this pack's concern.
    no_prints = r1.model_copy(
        update={
            "nodes": [n for n in r1.nodes if not n.id.startswith("prc_")],
            "edges": [
                e
                for e in r1.edges
                if not (e.source.startswith("prc_") or e.target.startswith("prc_"))
            ],
        }
    )
    result = generate(no_prints, registry, FakeJobRunner(leaky_cad), store)

    assert result.ok
    assert result.version is not None
    assert len(artefacts(result.version)) == 4
