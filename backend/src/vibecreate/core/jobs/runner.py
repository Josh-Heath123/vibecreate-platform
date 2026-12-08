"""Job specs and results, the runner protocol, and an in-process fake for unit tests.

A job is a command run in a container image with read-only input files under ``/in`` and
a writable ``/out``. Everything a job writes to ``/out`` comes back as an output file.
Core knows nothing about what a job does: CAD, firmware builds and anything else are
just images and commands supplied by packs.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Protocol

from vibecreate.core.model.frozen import FrozenDict

MiB = 1024 * 1024

DEFAULT_TIMEOUT_S = 120.0
DEFAULT_MEMORY_BYTES = 2048 * MiB
DEFAULT_CPUS = 2.0
DEFAULT_MAX_OUTPUT_BYTES = 200 * MiB
DEFAULT_LOG_LIMIT_BYTES = 64 * 1024


@dataclass(frozen=True)
class JobSpec:
    """What to run and with which limits.

    ``inputs`` maps relative file names to contents; they appear read-only under ``/in``.
    ``command`` runs with ``/out`` as the working directory.
    """

    image: str
    command: tuple[str, ...]
    inputs: FrozenDict[str, bytes] = field(default_factory=FrozenDict)
    timeout_s: float = DEFAULT_TIMEOUT_S
    memory_bytes: int = DEFAULT_MEMORY_BYTES
    cpus: float = DEFAULT_CPUS
    pids_limit: int = 256
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES
    log_limit_bytes: int = DEFAULT_LOG_LIMIT_BYTES

    def __post_init__(self) -> None:
        if not self.command:
            raise ValueError("a job needs a command")
        for name in self.inputs:
            check_relative_name(name)
        if self.timeout_s <= 0 or self.memory_bytes <= 0 or self.cpus <= 0:
            raise ValueError("timeout, memory and CPU limits must be positive")


@dataclass(frozen=True)
class JobResult:
    """What a job produced.

    ``outputs`` maps paths relative to ``/out`` to contents. It is empty if the job timed
    out or its output was rejected (``error`` says why; for example it was larger than
    ``max_output_bytes`` or contained something other than regular files and folders).
    ``stdout`` and ``stderr`` are truncated to the spec's ``log_limit_bytes``.
    """

    exit_code: int | None
    stdout: str
    stderr: str
    outputs: FrozenDict[str, bytes]
    duration_s: float
    timed_out: bool = False
    error: str | None = None

    @property
    def ok(self) -> bool:
        """True if the job exited 0 in time and its output was accepted."""
        return self.exit_code == 0 and not self.timed_out and self.error is None


class JobRunner(Protocol):
    """Runs a job to completion in a sandbox."""

    def run(self, spec: JobSpec) -> JobResult:
        """Run ``spec`` and return its result. Never raises for a failing job."""
        ...


def check_relative_name(name: str) -> str:
    """Return ``name`` if it is a safe relative path (no ``..``, not absolute), else raise."""
    parts = name.split("/")
    if not name or name.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"{name!r} is not a safe relative file name")
    return name


def truncate(text: str, limit: int) -> str:
    """Return ``text`` cut to at most ``limit`` UTF-8 bytes, marking the cut."""
    data = text.encode()
    if len(data) <= limit:
        return text
    return data[:limit].decode(errors="ignore") + "\n[truncated]"


FakeHandler = Callable[[JobSpec], Mapping[str, bytes] | JobResult]
"""What :class:`FakeJobRunner` runs instead of a container: outputs, or a full result."""


class FakeJobRunner:
    """An in-process runner for unit tests: calls a handler instead of a container.

    The handler gets the spec and returns either the output files (the job then exited
    0) or a complete :class:`JobResult`. Every spec it was given is kept in ``specs``.
    The output size limit is applied as the Docker runner applies it.
    """

    def __init__(self, handler: FakeHandler) -> None:
        self._handler = handler
        self.specs: list[JobSpec] = []

    def run(self, spec: JobSpec) -> JobResult:
        """Run the handler for ``spec``."""
        self.specs.append(spec)
        produced = self._handler(spec)
        if isinstance(produced, JobResult):
            return produced
        outputs = {check_relative_name(name): data for name, data in produced.items()}
        if sum(len(data) for data in outputs.values()) > spec.max_output_bytes:
            return JobResult(
                exit_code=0,
                stdout="",
                stderr="",
                outputs=FrozenDict(),
                duration_s=0.0,
                error=f"output exceeds {spec.max_output_bytes} bytes",
            )
        return JobResult(
            exit_code=0, stdout="", stderr="", outputs=FrozenDict(outputs), duration_s=0.0
        )
