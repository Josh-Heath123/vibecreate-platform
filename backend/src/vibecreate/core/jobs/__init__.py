"""Sandboxed job runner: run an image and command with no network and hard limits.

``run_job`` runs a :class:`JobSpec` with the Docker runner. Code that should be testable
without Docker takes a :class:`JobRunner` instead (``FakeJobRunner`` in unit tests).
"""

from vibecreate.core.jobs.docker import DockerJobRunner
from vibecreate.core.jobs.runner import FakeJobRunner, JobResult, JobRunner, JobSpec


def run_job(spec: JobSpec) -> JobResult:
    """Run ``spec`` in a Docker sandbox and return its result."""
    return DockerJobRunner().run(spec)


__all__ = ["DockerJobRunner", "FakeJobRunner", "JobResult", "JobRunner", "JobSpec", "run_job"]
