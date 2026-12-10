"""The firmware generator end to end: PlatformIO in the firmware sandbox image."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from fixtures.firmware import generate, set_pan_range, sha, stale
from fixtures.generation import artefacts
from fixtures.wiring import PAN_SIGNAL, move_wire
from vibecreate.core.jobs import DockerJobRunner
from vibecreate.core.model.changes import ChangeSet, apply_change_set
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.registry import PackRegistry
from vibecreate.core.storage import LocalArtefactStore
from vibecreate.core.validation.findings import Finding
from vibecreate.packs.firmware import make_generator
from vibecreate.packs.firmware.templates import DEFAULT_TEMPLATES, SERVO, SERVO_TEMPLATE

pytestmark = pytest.mark.docker

ESP_IMAGE_MAGIC = 0xE9


@pytest.fixture
def store(tmp_path: Path) -> LocalArtefactStore:
    return LocalArtefactStore(tmp_path / "artefacts")


def built(
    version: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> ProjectVersion:
    change_set = generate(version, registry, store, DockerJobRunner())
    assert isinstance(change_set, ChangeSet), change_set
    result = apply_change_set(version, change_set, registry)
    assert result.version is not None and result.findings == (), result.findings
    return result.version


def case_statuses(version: ProjectVersion, store: LocalArtefactStore) -> dict[str, str]:
    report = json.loads(store.get(artefacts(version)["cmp_firmware/tests.json"].path))
    return {
        case["name"]: case["status"]
        for suite in report["test_suites"]
        for case in suite["test_cases"]
    }


def test_r3_compiles_and_passes_its_host_tests(
    r3: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    version = built(r3, registry, store)

    found = artefacts(version)
    binary = store.get(found["cmp_firmware/firmware.bin"].path)
    assert binary[0] == ESP_IMAGE_MAGIC
    assert 100_000 < len(binary) < 1_310_720  # fits the default app partition
    cases = case_statuses(version, store)
    assert cases["test_pan_is_clamped_to_0_180"] == "PASSED"
    assert cases["test_tilt_is_clamped_to_0_90"] == "PASSED"
    assert set(cases.values()) == {"PASSED"}
    assert b"[SUCCESS]" in store.get(found["cmp_firmware/build.log"].path)


def test_r2_compiles_and_passes_its_host_tests(
    r2: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    version = built(r2, registry, store)

    binary = store.get(artefacts(version)["cmp_firmware/firmware.bin"].path)
    assert binary[0] == ESP_IMAGE_MAGIC
    assert set(case_statuses(version, store).values()) == {"PASSED"}


def test_moving_the_pan_signal_gives_a_new_binary(
    r3: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    before = built(r3, registry, store)
    moved = move_wire(before, registry, PAN_SIGNAL, "prt_mcu_gpio_25").version
    assert moved is not None
    assert "cmp_firmware/firmware.bin" in stale(moved)

    after = built(moved, registry, store)

    assert stale(after) == set()
    for key in ("cmp_firmware/firmware.bin", "cmp_firmware/source.tar.gz"):
        assert sha(after, key) != sha(before, key), key


def test_a_narrower_pan_range_is_proven_by_a_host_test(
    r3: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    narrowed = set_pan_range(r3, registry, 30, 150).version
    assert narrowed is not None

    version = built(narrowed, registry, store)

    assert case_statuses(version, store)["test_pan_is_clamped_to_30_150"] == "PASSED"


def test_a_template_that_does_not_compile_is_a_build_failure(
    r3: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    broken = replace(SERVO_TEMPLATE, globals=SERVO_TEMPLATE.globals + "\nthis is not C++;")
    registry.for_pack("test").generator(
        "test.broken", make_generator({**DEFAULT_TEMPLATES, SERVO: broken})
    )

    findings = generate(r3, registry, store, DockerJobRunner(), name="test.broken")

    assert isinstance(findings, list)
    assert [f.code for f in findings if isinstance(f, Finding)] == ["firmware.build_failed"]
    assert "error" in findings[0].message
    assert "main.cpp" in findings[0].message


def test_generating_twice_gives_identical_source_archives(
    r3: ProjectVersion, registry: PackRegistry, store: LocalArtefactStore
) -> None:
    first, second = built(r3, registry, store), built(r3, registry, store)

    key = "cmp_firmware/source.tar.gz"
    assert sha(first, key) == sha(second, key)
