"""Generate R1's enclosure in the CAD sandbox and print the findings and output paths.

Usage (through ``just cad-r1 [profile]``)::

    python scripts/cad_r1.py [--profile ID] [--profiles DIR] [--store DIR]

R1 is the reference fixture under ``tests/fixtures``. The print processes are pointed at
``--profile`` (default: the bundled 220 x 220 x 250 mm example) with a change set, the
generator runs in Docker, and its change set is applied. ``--profiles`` adds a folder of
your own printer profiles. Exits 1 if generation fails or leaves an error.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND / "tests"))  # the reference fixtures live with the tests

from fixtures import fixture_pack  # noqa: E402
from fixtures.r1_enclosure import build_r1  # noqa: E402
from vibecreate.core.jobs import DockerJobRunner  # noqa: E402
from vibecreate.core.model.changes import ChangeSet, UpdateNode, apply_change_set  # noqa: E402
from vibecreate.core.model.nodes import Artefact, Parameter, Process  # noqa: E402
from vibecreate.core.model.project import ProjectVersion  # noqa: E402
from vibecreate.core.packs.generate import run_generator  # noqa: E402
from vibecreate.core.packs.registry import PackRegistry  # noqa: E402
from vibecreate.core.storage import LocalArtefactStore  # noqa: E402
from vibecreate.core.validation.findings import Finding, has_errors  # noqa: E402
from vibecreate.packs.fdm import DEFAULT_PROFILE, PROFILE_PARAMETER, load_profiles  # noqa: E402
from vibecreate.packs.mechanical.enclosure import NAME as ENCLOSURE  # noqa: E402


def use_profile(version: ProjectVersion, registry: PackRegistry, profile: str) -> ProjectVersion:
    """Point every print process at ``profile`` with one change set."""
    operations = [
        UpdateNode(
            node=p.model_copy(
                update={"parameters": {**p.parameters, PROFILE_PARAMETER: Parameter(value=profile)}}
            ),
            reason=f"print on {profile}",
        )
        for p in version.nodes
        if isinstance(p, Process)
    ]
    change_set = ChangeSet(
        id="cs_cad_r1_profile", author="user", summary="choose printer", operations=operations
    )
    result = apply_change_set(version, change_set, registry)
    if result.version is None:
        report(result.findings)
        raise SystemExit(1)
    return result.version


def report(findings: tuple[Finding, ...] | list[Finding]) -> None:
    print("Findings:" if findings else "Findings: none")
    for f in findings:
        print(f"  {f.severity:7} {f.code}: {f.message}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", default=DEFAULT_PROFILE)
    parser.add_argument("--profiles", type=Path, action="append", default=[])
    parser.add_argument("--store", type=Path, default=BACKEND.parent / "var" / "artefacts")
    args = parser.parse_args()

    profiles = load_profiles(*args.profiles)
    registry = PackRegistry()
    fixture_pack.register_all(registry, profiles)
    version = use_profile(build_r1(registry), registry, args.profile)
    profile = profiles.get(args.profile)
    print(f"Printer profile: {args.profile} ({profile.name if profile else 'not loaded'})")

    store = LocalArtefactStore(args.store)
    started = time.monotonic()
    change_set = run_generator(version, registry, ENCLOSURE, "cmp_base", DockerJobRunner(), store)
    print(f"Generation took {time.monotonic() - started:.1f} s")
    if not isinstance(change_set, ChangeSet):
        print("Generation failed:")
        report(change_set)
        return 1
    result = apply_change_set(version, change_set, registry)
    report(result.findings)
    for op in change_set.operations:
        node = getattr(op, "node", None)
        if isinstance(node, Artefact):
            values = {k: v.value for k, v in node.parameters.items()}
            box = " x ".join(f"{values[f'bounding_box_{a}']}" for a in "xyz")
            tight = values.get("watertight")
            extra = f", watertight: {tight}" if tight is not None else ""
            print(f"{values['file']:10} {store.path(node.path)}")
            print(f"{'':10} {box}{extra}")
    return 0 if result.ok and not has_errors(result.findings) else 1


if __name__ == "__main__":
    raise SystemExit(main())
