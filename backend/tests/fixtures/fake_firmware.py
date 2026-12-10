"""A stand-in for the firmware job, for unit tests that run the generator without Docker.

It unpacks the source archive the generator sends, and returns what the real job
returns: a "binary" whose bytes change with the sources, the archive itself, a build
log, a PlatformIO-style test report and ``result.json``. Variants fail the build or the
tests, or tamper with the archive.
"""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from collections.abc import Mapping

from vibecreate.core.jobs.runner import JobSpec

ARCHIVE = "source.tar.gz"


def sources(spec: JobSpec) -> dict[str, bytes]:
    """The files in the job's source archive, by path inside it."""
    files: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(spec.inputs[ARCHIVE]), mode="r:gz") as tar:
        for member in tar.getmembers():
            handle = tar.extractfile(member)
            if handle is not None:
                files[member.name] = handle.read()
    return files


def fake_firmware(
    spec: JobSpec, *, build_ok: bool = True, tests_ok: bool = True
) -> Mapping[str, bytes]:
    """Outputs of the firmware job for ``spec``."""
    files = sources(spec)
    digest = hashlib.sha256(b"".join(files[p] for p in sorted(files))).digest()
    test_source = files["firmware/test/test_control/test_main.cpp"].decode()
    cases = [
        {"name": line.split("(")[1].rstrip(");"), "status": "PASSED" if tests_ok else "FAILED"}
        for line in test_source.splitlines()
        if "RUN_TEST(" in line
    ]
    log = "$ pio run -e esp32\n"
    log += "Compiling .pio/build/esp32/src/main.cpp.o\n"
    if not build_ok:
        log += "src/main.cpp:12:1: error: 'oops' does not name a type\n[exit 1]\n"
    log += "$ pio test -e native\n" + ("" if tests_ok else "test_main.cpp:40:test_x:FAIL\n")
    outputs = {
        ARCHIVE: spec.inputs[ARCHIVE],
        "build.log": log.encode(),
        "tests.json": json.dumps({"test_suites": [{"test_cases": cases}]}).encode(),
        "result.json": json.dumps(
            {"build_ok": build_ok, "tests_ok": build_ok and tests_ok}
        ).encode(),
    }
    if build_ok:
        outputs["firmware.bin"] = b"\xe9" + digest * 32
    return outputs


def broken_build(spec: JobSpec) -> Mapping[str, bytes]:
    """The build fails with a compile error."""
    return fake_firmware(spec, build_ok=False)


def failing_tests(spec: JobSpec) -> Mapping[str, bytes]:
    """The build succeeds and a host test fails."""
    return fake_firmware(spec, tests_ok=False)


def tampered_archive(spec: JobSpec) -> Mapping[str, bytes]:
    """The job returns a source archive other than the one it was given."""
    return {**fake_firmware(spec), ARCHIVE: b"not the archive"}
