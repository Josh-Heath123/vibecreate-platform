"""The firmware sandbox job: build and test a generated PlatformIO project.

Runs only in the firmware image (``infra/images/firmware``), as::

    python /in/firmware_job.py /in/source.tar.gz /out

It unpacks the source archive into a scratch folder under ``/out`` (``/tmp`` is small
and ``noexec``, and the host tests are executables), compiles the
``esp32`` environment and runs the host tests (``pio test -e native``), then writes to
``/out``:

- ``firmware.bin`` (only if the build succeeded);
- ``source.tar.gz``, a copy of the archive it built;
- ``build.log``, the build and test output;
- ``tests.json``, PlatformIO's test report (only if the tests ran);
- ``result.json``: ``{"build_ok", "tests_ok", "build_exit", "tests_exit"}``.

A failing build or failing tests are results, not job failures: the job exits 0 and
the generator turns them into findings. Only the standard library is used, so this
file is also checked with the back end's linters (it is never imported there).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ARCHIVE_ROOT = "firmware"
"""The archive's top-level folder (``sources.ARCHIVE_ROOT``): the PlatformIO project."""
PRELOADED_LIBDEPS = Path("/opt/vibecreate/libdeps")
"""Per-env libdeps resolved at image build time (Unity, which ``pio test`` installs into
each project and would otherwise download)."""
BUILD_ENV = "esp32"
TEST_ENV = "native"


def run(command: list[str], cwd: Path, log: list[str], temp: Path) -> int:
    """Run ``command`` in ``cwd``, appending its combined output to ``log``.

    ``TMPDIR`` is ``temp``: some tools (esptool is a PyInstaller binary) unpack and run
    code from the temporary folder, and ``/tmp`` is ``noexec`` in the sandbox.
    """
    log.append(f"$ {' '.join(command)}\n")
    completed = subprocess.run(
        command,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
        env={**os.environ, "TMPDIR": str(temp)},
    )
    log.append(completed.stdout.decode(errors="replace"))
    log.append(f"[exit {completed.returncode}]\n")
    return completed.returncode


def main(archive: Path, out: Path) -> int:
    """Build and test the project in ``archive``; write the results to ``out``."""
    work = out / ".work"
    work.mkdir()
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(work, filter="data")
    project = work / ARCHIVE_ROOT
    if PRELOADED_LIBDEPS.is_dir():
        shutil.copytree(PRELOADED_LIBDEPS, project / ".pio" / "libdeps")

    temp = work / "tmp"
    temp.mkdir()
    log: list[str] = []
    build_exit = run(["pio", "run", "-e", BUILD_ENV], project, log, temp)
    binary = project / ".pio" / "build" / BUILD_ENV / "firmware.bin"
    if build_exit == 0 and binary.is_file():
        shutil.copyfile(binary, out / "firmware.bin")

    report = work / "tests.json"
    tests_exit = run(
        ["pio", "test", "-e", TEST_ENV, "--json-output-path", str(report)], project, log, temp
    )
    if report.is_file():
        shutil.copyfile(report, out / "tests.json")

    shutil.copyfile(archive, out / "source.tar.gz")
    (out / "build.log").write_text("".join(log))
    result = {
        "build_ok": build_exit == 0 and binary.is_file(),
        "tests_ok": tests_exit == 0 and report.is_file(),
        "build_exit": build_exit,
        "tests_exit": tests_exit,
    }
    (out / "result.json").write_text(json.dumps(result, indent=2, sort_keys=True))
    shutil.rmtree(work)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), Path(sys.argv[2])))
