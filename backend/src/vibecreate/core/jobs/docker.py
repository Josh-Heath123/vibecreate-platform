"""Run jobs in Docker containers through the ``docker`` CLI (no Docker SDK).

Every container runs with: no network, a non-root user, a read-only root filesystem,
read-only ``/in``, writable ``/out`` and a small ``/tmp`` tmpfs, all capabilities
dropped, ``no-new-privileges``, a PID limit, memory and CPU limits, and is removed
afterwards. A job that outlives its timeout is killed and reported ``timed_out``.

Output is read back from the host only after the container has stopped. Anything that
is not a regular file or folder (a symlink, for example, which could point at a host
path) rejects the whole output, as does output larger than ``max_output_bytes``.
"""

from __future__ import annotations

import os
import secrets
import stat
import subprocess
import tempfile
import time
from pathlib import Path

from vibecreate.core.jobs.runner import JobResult, JobSpec, truncate
from vibecreate.core.model.frozen import FrozenDict

NOBODY = 65534
TMPFS_BYTES = 64 * 1024 * 1024


class DockerJobRunner:
    """A :class:`~vibecreate.core.jobs.runner.JobRunner` that uses ``docker run``.

    ``docker`` is the CLI to call. ``work_root`` is where per-job input and output
    folders are created (the system temporary folder by default); it must be visible to
    the Docker daemon for bind mounts.
    """

    def __init__(self, docker: str = "docker", work_root: Path | None = None) -> None:
        self.docker = docker
        self.work_root = work_root

    def command(self, spec: JobSpec, name: str, in_dir: Path, out_dir: Path) -> list[str]:
        """Return the ``docker run`` argument list for ``spec`` (exposed for tests)."""
        uid = os.getuid() or NOBODY
        gid = os.getgid() or NOBODY
        return [
            self.docker,
            "run",
            "--rm",
            "--name",
            name,
            "--network",
            "none",
            "--user",
            f"{uid}:{gid}",
            "--read-only",
            "--tmpfs",
            f"/tmp:rw,noexec,nosuid,nodev,size={TMPFS_BYTES}",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            str(spec.pids_limit),
            "--memory",
            str(spec.memory_bytes),
            "--memory-swap",
            str(spec.memory_bytes),
            "--cpus",
            f"{spec.cpus:g}",
            "--env",
            "HOME=/tmp",
            "--volume",
            f"{in_dir}:/in:ro",
            "--volume",
            f"{out_dir}:/out:rw",
            "--workdir",
            "/out",
            spec.image,
            *spec.command,
        ]

    def run(self, spec: JobSpec) -> JobResult:
        """Run ``spec`` in a fresh container and collect ``/out``."""
        with tempfile.TemporaryDirectory(prefix="vc-job-", dir=self.work_root) as work:
            in_dir, out_dir = Path(work, "in"), Path(work, "out")
            in_dir.mkdir()
            out_dir.mkdir()
            for name, data in spec.inputs.items():
                path = in_dir / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                path.chmod(0o444)
            for folder in (in_dir, *(p for p in in_dir.rglob("*") if p.is_dir())):
                folder.chmod(0o755)
            if os.getuid() == 0:
                # The job runs as nobody, which must be able to write /out.
                out_dir.chmod(0o777)

            name = f"vc-job-{secrets.token_hex(6)}"
            argv = self.command(spec, name, in_dir, out_dir)
            started = time.monotonic()
            try:
                completed = subprocess.run(
                    argv, capture_output=True, timeout=spec.timeout_s, check=False
                )
            except subprocess.TimeoutExpired as exc:
                self._remove(name)
                return JobResult(
                    exit_code=None,
                    stdout=truncate(_text(exc.stdout), spec.log_limit_bytes),
                    stderr=truncate(_text(exc.stderr), spec.log_limit_bytes),
                    outputs=FrozenDict(),
                    duration_s=time.monotonic() - started,
                    timed_out=True,
                    error=f"timed out after {spec.timeout_s:g} s",
                )
            duration = time.monotonic() - started
            outputs, problem = collect_outputs(out_dir, spec.max_output_bytes)
            return JobResult(
                exit_code=completed.returncode,
                stdout=truncate(_text(completed.stdout), spec.log_limit_bytes),
                stderr=truncate(_text(completed.stderr), spec.log_limit_bytes),
                outputs=FrozenDict(outputs),
                duration_s=duration,
                error=problem,
            )

    def _remove(self, name: str) -> None:
        """Kill and remove a container, ignoring a container that is already gone."""
        subprocess.run(
            [self.docker, "rm", "--force", name], capture_output=True, timeout=60, check=False
        )


def collect_outputs(out_dir: Path, max_bytes: int) -> tuple[dict[str, bytes], str | None]:
    """Read every file under ``out_dir``, or return why the output is rejected.

    Uses ``lstat`` throughout, so a symlink is never followed. Sizes are checked before
    any file is read.
    """
    files: list[tuple[str, Path]] = []
    total = 0
    for path in sorted(_walk(out_dir)):
        mode = path.lstat().st_mode
        relative = path.relative_to(out_dir).as_posix()
        if stat.S_ISDIR(mode):
            continue
        if not stat.S_ISREG(mode):
            return {}, f"output {relative!r} is not a regular file"
        total += path.lstat().st_size
        if total > max_bytes:
            return {}, f"output exceeds {max_bytes} bytes"
        files.append((relative, path))
    try:
        return {relative: path.read_bytes() for relative, path in files}, None
    except OSError as exc:
        return {}, f"output could not be read: {exc}"


def _walk(folder: Path) -> list[Path]:
    """All entries under ``folder`` without following symlinks."""
    entries: list[Path] = []
    for root, dirs, names in os.walk(folder, followlinks=False):
        entries += [Path(root, n) for n in (*dirs, *names)]
    return entries


def _text(data: bytes | str | None) -> str:
    if data is None:
        return ""
    return data if isinstance(data, str) else data.decode(errors="replace")
