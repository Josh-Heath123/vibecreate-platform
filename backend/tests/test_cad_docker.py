"""The enclosure generator end to end: the real CAD job in the sandbox image."""

from __future__ import annotations

from pathlib import Path

import pytest

from fixtures.builders import q
from fixtures.generation import artefacts, generate, update, use_profile
from fixtures.second_board import build_second_board
from vibecreate.core.jobs import DockerJobRunner
from vibecreate.core.model.dependencies import is_artefact_stale
from vibecreate.core.model.nodes import Artefact
from vibecreate.core.model.project import ProjectVersion, validate
from vibecreate.core.model.units import Quantity
from vibecreate.core.packs.registry import PackRegistry
from vibecreate.core.storage import LocalArtefactStore
from vibecreate.core.validation.findings import has_errors
from vibecreate.packs import fdm, mechanical

pytestmark = pytest.mark.docker


@pytest.fixture
def store(tmp_path: Path) -> LocalArtefactStore:
    return LocalArtefactStore(tmp_path / "artefacts")


def value(artefact: Artefact, name: str) -> object:
    return artefact.parameters[name].value


def mm(artefact: Artefact, name: str) -> float:
    quantity = value(artefact, name)
    assert isinstance(quantity, Quantity), name
    return float(quantity.to_pint().to("mm").magnitude)


def check_files(version: ProjectVersion, store: LocalArtefactStore) -> None:
    """STEP files start with the ISO 10303 header; STL files are watertight meshes."""
    for key, artefact in artefacts(version).items():
        data = store.get(artefact.path)
        if key.endswith(".step"):
            assert data.startswith(b"ISO-10303-21;"), key
        else:
            assert value(artefact, "watertight") is True, key
            count = value(artefact, "triangle_count")
            assert isinstance(count, int) and count > 0, key


def test_r1_on_the_default_profile(
    r1: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    result = generate(r1, registry, DockerJobRunner(), store)

    assert result.version is not None
    assert not has_errors(result.findings)
    assert validate(result.version, registry) == []
    found = artefacts(result.version)
    assert sorted(found) == [
        "cmp_base/base.step",
        "cmp_base/base.stl",
        "cmp_lid/lid.step",
        "cmp_lid/lid.stl",
    ]
    check_files(result.version, store)
    base = found["cmp_base/base.stl"]
    # 70 x 50 board, 2 mm clearance and 2.4 mm walls on each side; floor + 20.6 mm inside.
    sizes = [mm(base, f"bounding_box_{axis}") for axis in "xyz"]
    assert sizes == pytest.approx([78.8, 58.8, 23.0], abs=0.01)


def test_second_board_without_r1_code(store: LocalArtefactStore) -> None:
    registry = PackRegistry(strict=True)
    mechanical.register(registry.for_pack(mechanical.PACK))
    fdm.register(registry.for_pack(fdm.PACK))
    second = build_second_board(registry)

    result = generate(second, registry, DockerJobRunner(), store, "cmp_case")

    assert result.version is not None
    assert validate(result.version, registry) == []
    check_files(result.version, store)
    case = artefacts(result.version)["cmp_case/base.stl"]
    # 100 mm board, 3 mm clearance and 2 mm walls on each side.
    assert mm(case, "bounding_box_x") == pytest.approx(110, abs=0.01)


def test_small_printer_with_an_enlarged_board(
    r1: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    version = use_profile(r1, registry, "generic_small_180")
    version = update(version, registry, "cmp_board", length=q(190, "mm"))

    result = generate(version, registry, DockerJobRunner(), store)

    assert not result.ok
    assert {f.code for f in result.new_errors} == {"fdm.exceeds_build_volume"}


def test_regeneration_after_a_wall_change(
    r1: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    runner = DockerJobRunner()
    first = generate(r1, registry, runner, store).version
    assert first is not None
    before = {key: value(a, "sha256") for key, a in artefacts(first).items()}

    thicker = update(first, registry, "cmp_base", wall_thickness=q(3, "mm"))
    assert all(is_artefact_stale(thicker, a.id) for a in artefacts(thicker).values())

    second = generate(thicker, registry, runner, store).version
    assert second is not None
    for key, artefact in artefacts(second).items():
        assert value(artefact, "sha256") != before[key], key
        assert not is_artefact_stale(second, artefact.id), key
    check_files(second, store)
