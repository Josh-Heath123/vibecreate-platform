"""Job runner unit tests: specs, the fake runner, the Docker argument list and output
collection. The container behaviour itself is tested in test_jobs_docker.py."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from vibecreate.core.jobs import DockerJobRunner, FakeJobRunner, JobResult, JobSpec
from vibecreate.core.jobs.docker import collect_outputs
from vibecreate.core.jobs.runner import check_relative_name, truncate
from vibecreate.core.model.frozen import FrozenDict


def spec(**overrides: Any) -> JobSpec:
    return replace(JobSpec(image="img", command=("run",)), **overrides)


def test_spec_defaults_match_the_task() -> None:
    job = spec()

    assert job.timeout_s == 120
    assert job.memory_bytes == 2 * 1024**3
    assert job.cpus == 2


@pytest.mark.parametrize("name", ["", "/etc/passwd", "../x", "a/../b", "a//b", "./a"])
def test_unsafe_input_names_are_rejected(name: str) -> None:
    with pytest.raises(ValueError, match="not a safe relative file name"):
        spec(inputs=FrozenDict({name: b""}))


def test_relative_names_may_have_folders() -> None:
    assert check_relative_name("cad/job.py") == "cad/job.py"


@pytest.mark.parametrize(
    "overrides", [{"command": ()}, {"timeout_s": 0}, {"memory_bytes": -1}, {"cpus": 0}]
)
def test_invalid_specs_are_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        spec(**overrides)


def test_truncate_marks_the_cut() -> None:
    assert truncate("short", 10) == "short"
    assert truncate("x" * 20, 10) == "x" * 10 + "\n[truncated]"
    # A multi-byte character cut in half is dropped, not mangled.
    assert truncate("é" * 3, 3) == "é\n[truncated]"


def test_fake_runner_returns_handler_outputs_and_records_specs() -> None:
    runner = FakeJobRunner(lambda s: {"out.txt": b"done", "sub/x.bin": b"\x00"})
    job = spec()

    result = runner.run(job)

    assert result.ok
    assert result.outputs == {"out.txt": b"done", "sub/x.bin": b"\x00"}
    assert runner.specs == [job]


def test_fake_runner_passes_a_full_result_through() -> None:
    failed = JobResult(exit_code=3, stdout="", stderr="boom", outputs=FrozenDict(), duration_s=1)
    result = FakeJobRunner(lambda s: failed).run(spec())

    assert result is failed
    assert not result.ok


def test_fake_runner_applies_the_output_limit() -> None:
    result = FakeJobRunner(lambda s: {"big": b"x" * 11}).run(spec(max_output_bytes=10))

    assert not result.ok
    assert result.outputs == {}
    assert result.error == "output exceeds 10 bytes"


def test_docker_command_has_every_sandbox_flag(tmp_path: Path) -> None:
    job = spec(timeout_s=5, memory_bytes=512 * 1024**2, cpus=1.5, pids_limit=64)

    argv = DockerJobRunner().command(job, "vc-job-x", tmp_path / "in", tmp_path / "out")
    flags = " ".join(argv)

    assert argv[:3] == ["docker", "run", "--rm"]
    for expected in (
        "--network none",
        "--read-only",
        "--cap-drop ALL",
        "--security-opt no-new-privileges",
        "--pids-limit 64",
        f"--memory {512 * 1024**2}",
        f"--memory-swap {512 * 1024**2}",
        "--cpus 1.5",
        f"--volume {tmp_path / 'in'}:/in:ro",
        f"--volume {tmp_path / 'out'}:/out:rw",
        "--tmpfs /tmp:rw,noexec,nosuid,nodev,size=",
    ):
        assert expected in flags
    user = argv[argv.index("--user") + 1]
    assert not user.startswith("0:")
    assert argv[-2:] == ["img", "run"]


def test_collect_outputs_reads_nested_files(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "b.txt").write_bytes(b"b")
    (tmp_path / "c.txt").write_bytes(b"c")

    assert collect_outputs(tmp_path, 100) == ({"a/b.txt": b"b", "c.txt": b"c"}, None)


def test_collect_outputs_rejects_output_over_the_limit(tmp_path: Path) -> None:
    (tmp_path / "big").write_bytes(b"x" * 101)

    assert collect_outputs(tmp_path, 100) == ({}, "output exceeds 100 bytes")


def test_collect_outputs_never_follows_a_symlink(tmp_path: Path) -> None:
    secret = tmp_path / "secret"
    secret.write_text("host file")
    out = tmp_path / "out"
    out.mkdir()
    (out / "link").symlink_to(secret)
    (out / "dir_link").symlink_to(tmp_path)

    outputs, problem = collect_outputs(out, 100)

    assert outputs == {}
    assert problem is not None and "not a regular file" in problem


def test_collect_outputs_reports_unreadable_files(tmp_path: Path) -> None:
    locked = tmp_path / "locked"
    locked.write_bytes(b"x")
    locked.chmod(0)
    if os.access(locked, os.R_OK):  # running as root: permissions are not enforced
        locked.chmod(0o644)
        return

    outputs, problem = collect_outputs(tmp_path, 100)

    assert outputs == {}
    assert problem is not None and problem.startswith("output could not be read")
