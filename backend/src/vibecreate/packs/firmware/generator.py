"""The ``firmware.platformio`` generator: model -> PlatformIO project -> binary and tests.

- ``read``: :func:`.inputs.firmware_inputs` (MCU, servos, I2C devices, requirements).
- ``job``: the generated project as a deterministic source archive, built and tested in
  the firmware image by ``job/firmware_job.py`` (``pio run -e esp32``, then
  ``pio test -e native``), with no network.
- ``artefacts``: ``firmware.bin``, ``source.tar.gz``, ``build.log`` and ``tests.json``,
  each representing the firmware module. The binary, the sources and the log are made
  from everything read; the test results only from what the host tests use (the module,
  the servos and their requirements), so moving a pin leaves them fresh. A failed build
  is ``firmware.build_failed`` and failing tests ``firmware.tests_failed``, each with a
  log excerpt; neither is an exception.

:func:`make_generator` takes the peripheral templates, so tests can inject a template
that does not compile, or one that needs a library the image does not have.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from importlib import resources
from typing import Any

from vibecreate.core.jobs.runner import JobResult, JobSpec, MiB
from vibecreate.core.model.frozen import FrozenDict
from vibecreate.core.model.nodes import ParameterValue
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.model.units import Quantity
from vibecreate.core.packs.generators import ArtefactDraft, GeneratorInputs, GeneratorSpec
from vibecreate.core.validation.findings import Finding, error
from vibecreate.packs.firmware.inputs import FirmwareInputs, firmware_inputs
from vibecreate.packs.firmware.sources import project_files, source_archive
from vibecreate.packs.firmware.templates import DEFAULT_TEMPLATES, PeripheralTemplate

NAME = "firmware.platformio"
FIRMWARE_IMAGE = "vibecreate-firmware:latest"
SCRIPT = "firmware_job.py"
ARCHIVE = "source.tar.gz"
TIMEOUT_S = 600.0
EXCERPT_LINES = 30

Inputs = GeneratorInputs[FirmwareInputs]
ReadStep = Callable[[ProjectVersion, str], Inputs | list[Finding]]
JobStep = Callable[[Inputs], JobSpec]
ArtefactsStep = Callable[[Inputs, JobResult], list[ArtefactDraft] | list[Finding]]


def read(templates: Mapping[str, PeripheralTemplate]) -> ReadStep:
    """The read step for ``templates``."""

    def read_step(version: ProjectVersion, target_id: str) -> Inputs | list[Finding]:
        inputs = firmware_inputs(version, target_id, dict(templates))
        if isinstance(inputs, list):
            return inputs
        return GeneratorInputs(values=inputs, read=inputs.read)

    return read_step


def archive(inputs: FirmwareInputs, templates: Mapping[str, PeripheralTemplate]) -> bytes:
    """The deterministic source archive of the project generated from ``inputs``."""
    return source_archive(project_files(inputs, dict(templates)))


def job(templates: Mapping[str, PeripheralTemplate]) -> JobStep:
    """The job step for ``templates``: build and test the archive in the firmware image."""

    def job_step(inputs: Inputs) -> JobSpec:
        script = resources.files("vibecreate.packs.firmware").joinpath("job", SCRIPT)
        return JobSpec(
            image=FIRMWARE_IMAGE,
            command=("python", f"/in/{SCRIPT}", f"/in/{ARCHIVE}", "/out"),
            inputs=FrozenDict(
                {SCRIPT: script.read_bytes(), ARCHIVE: archive(inputs.values, templates)}
            ),
            timeout_s=TIMEOUT_S,
            memory_bytes=2048 * MiB,
            cpus=2.0,
            max_output_bytes=100 * MiB,
        )

    return job_step


def excerpt(log: str, lines: int = EXCERPT_LINES) -> str:
    """The lines of ``log`` that mention an error or a failed test, else its tail."""
    all_lines = log.splitlines()
    marked = [
        line
        for line in all_lines
        if re.search(r"\berror\b|:FAIL\b|\bFAILED\b|\bERRORED\b", line, re.IGNORECASE)
    ]
    return "\n".join((marked or all_lines)[-lines:])


def log_sections(log: str) -> tuple[str, str]:
    """The build and the test parts of the job's log (it runs ``pio run``, then ``pio test``)."""
    build, marker, tests = log.partition("$ pio test")
    return build, marker + tests


def test_counts(report: Mapping[str, Any]) -> dict[str, int]:
    """Passed, failed and errored test cases in PlatformIO's JSON test report."""
    counts = {"PASSED": 0, "FAILED": 0, "ERRORED": 0}
    for suite in report.get("test_suites", []):
        for case in suite.get("test_cases", []):
            status = str(case.get("status"))
            if status in counts:
                counts[status] += 1
    return {"passed": counts["PASSED"], "failed": counts["FAILED"], "errored": counts["ERRORED"]}


def artefacts(templates: Mapping[str, PeripheralTemplate]) -> ArtefactsStep:
    """The artefacts step for ``templates`` (see the module docstring)."""

    def artefacts_step(inputs: Inputs, result: JobResult) -> list[ArtefactDraft] | list[Finding]:
        values = inputs.values
        status = json.loads(result.outputs["result.json"])
        log = result.outputs.get("build.log", b"").decode(errors="replace")
        target = values.firmware_id
        if not status.get("build_ok"):
            return [
                error(
                    "firmware.build_failed",
                    f"{target} did not compile:\n{excerpt(log_sections(log)[0])}",
                    target,
                )
            ]
        report = json.loads(result.outputs.get("tests.json", b"{}"))
        counts = test_counts(report)
        if not status.get("tests_ok") or counts["failed"] or counts["errored"]:
            return [
                error(
                    "firmware.tests_failed",
                    f"{target} host tests failed ({counts['failed']} failed, "
                    f"{counts['errored']} errored):\n{excerpt(log_sections(log)[1])}",
                    target,
                )
            ]
        if result.outputs.get(ARCHIVE) != archive(values, templates):
            return [
                error(
                    "firmware.source_mismatch",
                    f"the job returned a {ARCHIVE} that is not the one it was given",
                    target,
                )
            ]
        binary = result.outputs.get("firmware.bin", b"")
        build: dict[str, ParameterValue] = {
            "platform": values.platform,
            "board": values.board,
        }

        def draft(
            file: str, media_type: str, name: str, recorded: Mapping[str, ParameterValue],
            made_from: frozenset[str] | None = None,
        ) -> ArtefactDraft:  # fmt: skip
            return ArtefactDraft(
                file=file,
                media_type=media_type,
                node_id=target,
                name=name,
                values=FrozenDict(recorded),
                inputs=made_from,
            )

        size = Quantity(value=len(binary), unit="byte")
        file_count = len(project_files(values, dict(templates)))
        return [
            draft("firmware.bin", "application/octet-stream", "Firmware binary",
                  {**build, "binary_size": size}),
            draft(ARCHIVE, "application/gzip", "Firmware source", {"file_count": file_count}),
            draft("build.log", "text/plain", "Firmware build log", build),
            draft("tests.json", "application/json", "Firmware host test results",
                  {"tests_passed": counts["passed"]}, values.tests_read),
        ]  # fmt: skip

    return artefacts_step


def make_generator(
    templates: Mapping[str, PeripheralTemplate] = DEFAULT_TEMPLATES,
) -> GeneratorSpec[FirmwareInputs]:
    """The firmware generator using ``templates`` (default: the bundled ones)."""
    return GeneratorSpec(
        read=read(templates),
        job=job(templates),
        artefacts=artefacts(templates),
        description="A PlatformIO project from the model, compiled and host-tested",
    )


GENERATOR = make_generator()

__all__ = ["FIRMWARE_IMAGE", "GENERATOR", "NAME", "archive", "make_generator"]
