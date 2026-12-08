"""The sandbox, tested against a real Docker daemon with the CAD image.

Each test runs a small Python command in the image and checks that the sandbox stops
it, or reports it, as the task requires.
"""

from __future__ import annotations

import pytest

from vibecreate.core.jobs import DockerJobRunner, JobResult, JobSpec, run_job
from vibecreate.core.model.frozen import FrozenDict
from vibecreate.packs.mechanical.enclosure import CAD_IMAGE

pytestmark = pytest.mark.docker


def python(code: str, **limits: float) -> JobResult:
    """Run ``code`` with Python in the CAD image."""
    timeout = limits.pop("timeout_s", 60)
    max_output = int(limits.pop("max_output_bytes", 1024 * 1024))
    spec = JobSpec(
        image=CAD_IMAGE,
        command=("python", "-c", code),
        timeout_s=timeout,
        max_output_bytes=max_output,
    )
    return DockerJobRunner().run(spec)


def test_a_job_reads_inputs_and_writes_outputs() -> None:
    spec = JobSpec(
        image=CAD_IMAGE,
        command=(
            "python",
            "-c",
            "import pathlib; d = pathlib.Path('/in/data/x.txt').read_text(); "
            "pathlib.Path('/out/sub').mkdir(); pathlib.Path('/out/sub/y.txt').write_text(d * 2); "
            "print('hello')",
        ),
        inputs=FrozenDict({"data/x.txt": b"ab"}),
    )

    result = run_job(spec)

    assert result.ok, result.stderr
    assert result.outputs == {"sub/y.txt": b"abab"}
    assert result.stdout == "hello\n"
    assert result.duration_s > 0


def test_a_job_that_opens_a_network_socket_fails() -> None:
    result = python(
        "import socket; socket.create_connection(('1.1.1.1', 53), timeout=5); print('online')"
    )

    assert result.exit_code != 0
    assert "online" not in result.stdout
    assert "OSError" in result.stderr or "unreachable" in result.stderr


def test_a_job_that_sleeps_past_the_timeout_is_killed() -> None:
    result = python("import time; time.sleep(60)", timeout_s=3)

    assert result.timed_out
    assert result.exit_code is None
    assert not result.ok
    assert result.duration_s < 30


@pytest.mark.parametrize("path", ["/etc/evil", "/in/evil", "/home/evil", "/evil"])
def test_a_job_that_writes_outside_out_fails(path: str) -> None:
    result = python(f"open({path!r}, 'w').write('x')")

    assert result.exit_code != 0
    assert "Read-only file system" in result.stderr or "Permission denied" in result.stderr


def test_the_job_user_is_not_root() -> None:
    result = python("import os; print(os.getuid(), os.getgid())")

    assert result.ok, result.stderr
    uid, gid = (int(v) for v in result.stdout.split())
    assert uid != 0 and gid != 0


def test_the_job_has_no_capabilities() -> None:
    result = python(
        "print([l for l in open('/proc/self/status') if l.startswith(('CapEff', 'NoNewPrivs'))])"
    )

    assert result.ok, result.stderr
    assert "CapEff:\\t0000000000000000" in result.stdout
    assert "NoNewPrivs:\\t1" in result.stdout


def test_output_over_the_size_limit_is_rejected() -> None:
    result = python("open('/out/big', 'wb').write(b'x' * 2_000_000)", max_output_bytes=1_000_000)

    assert result.exit_code == 0
    assert not result.ok
    assert result.outputs == {}
    assert result.error == "output exceeds 1000000 bytes"


def test_a_symlink_in_the_output_is_rejected() -> None:
    result = python("import os; os.symlink('/etc/passwd', '/out/passwd')")

    assert not result.ok
    assert result.outputs == {}
    assert result.error == "output 'passwd' is not a regular file"
