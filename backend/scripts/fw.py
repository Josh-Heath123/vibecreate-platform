"""Generate, compile and host-test a reference product's firmware in the sandbox.

Usage (through ``just fw-r3`` and ``just fw-r2``)::

    python scripts/fw.py r3|r2 [--store DIR]

The product is built from the reference fixtures under ``tests/fixtures`` through change
sets, the ``firmware.platformio`` generator runs in the firmware image with no network,
and its change set is applied. Prints the findings, the artefact paths and the binary
size. Exits 1 if generation fails or leaves an error.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND / "tests"))  # the reference fixtures live with the tests

from fixtures import fixture_pack  # noqa: E402
from fixtures.r2_data_logger import build_r2  # noqa: E402
from fixtures.r3_pan_tilt import build_r3  # noqa: E402
from vibecreate.core.jobs import DockerJobRunner  # noqa: E402
from vibecreate.core.model.changes import ChangeSet, apply_change_set  # noqa: E402
from vibecreate.core.model.nodes import Artefact  # noqa: E402
from vibecreate.core.packs.generate import run_generator  # noqa: E402
from vibecreate.core.packs.registry import PackRegistry  # noqa: E402
from vibecreate.core.storage import LocalArtefactStore  # noqa: E402
from vibecreate.core.validation.findings import Finding, has_errors  # noqa: E402
from vibecreate.packs.firmware import NAME  # noqa: E402

PRODUCTS = {"r2": build_r2, "r3": build_r3}


def report(findings: tuple[Finding, ...] | list[Finding]) -> None:
    print("Findings:" if findings else "Findings: none")
    for f in findings:
        print(f"  {f.severity:7} {f.code}: {f.message}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("product", choices=sorted(PRODUCTS))
    parser.add_argument("--store", type=Path, default=BACKEND.parent / "var" / "artefacts")
    args = parser.parse_args()

    registry = PackRegistry()
    fixture_pack.register_all(registry)
    version = PRODUCTS[args.product](registry)
    store = LocalArtefactStore(args.store)

    started = time.monotonic()
    change_set = run_generator(version, registry, NAME, "cmp_firmware", DockerJobRunner(), store)
    print(f"Generate, compile and test took {time.monotonic() - started:.1f} s")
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
            print(f"{values['file']:14} {store.path(node.path)}")
            if "binary_size" in values:
                print(f"{'':14} binary size {values['binary_size']}")
            if "tests_passed" in values:
                print(f"{'':14} host tests passed: {values['tests_passed']}")
    return 0 if result.ok and not has_errors(result.findings) else 1


if __name__ == "__main__":
    raise SystemExit(main())
