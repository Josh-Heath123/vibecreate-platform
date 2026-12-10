"""Helpers for tests that run the firmware generator on a reference product."""

from __future__ import annotations

from fixtures.builders import q
from fixtures.fake_firmware import fake_firmware
from fixtures.generation import artefacts
from fixtures.wiring import apply_update
from vibecreate.core.jobs.runner import FakeJobRunner, JobRunner
from vibecreate.core.model.changes import ApplyResult, ChangeSet
from vibecreate.core.model.dependencies import is_artefact_stale
from vibecreate.core.model.nodes import (
    Component,
    Parameter,
    Parameters,
    QuantityRange,
    RangeTarget,
    Requirement,
)
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.generate import run_generator
from vibecreate.core.packs.registry import PackRegistry
from vibecreate.core.storage import ArtefactStore
from vibecreate.core.validation.findings import Finding
from vibecreate.packs.firmware import NAME

PAN_INPUT = "prt_servo_pan_signal"
"""R3's pan servo signal input, which carries the pan ``command_range``."""


def generate(
    version: ProjectVersion,
    registry: PackRegistry,
    store: ArtefactStore,
    runner: JobRunner | None = None,
    name: str = NAME,
) -> ChangeSet | list[Finding]:
    """Run a firmware generator (by default with the fake job) for ``cmp_firmware``."""
    return run_generator(
        version, registry, name, "cmp_firmware", runner or FakeJobRunner(fake_firmware), store
    )


def set_pan_range(
    version: ProjectVersion, registry: PackRegistry, low: float, high: float
) -> ApplyResult:
    """Change the ``command_range`` of R3's pan servo input to ``low`` to ``high`` degrees."""
    servo = version.node("cmp_servo_pan")
    assert isinstance(servo, Component)
    commanded = QuantityRange(min=q(low, "degree"), max=q(high, "degree"))
    ports = tuple(
        p.model_copy(
            update={
                "properties": Parameters(
                    {**p.properties, "command_range": Parameter(value=commanded)}
                )
            }
        )
        if p.id == PAN_INPUT
        else p
        for p in servo.ports
    )
    return apply_update(version, registry, servo.model_copy(update={"ports": ports}))


def set_pan_requirement(
    version: ProjectVersion, registry: PackRegistry, low: float, high: float
) -> ApplyResult:
    """Change only the target of R3's pan range requirement to ``low`` to ``high`` degrees."""
    requirement = version.node("req_pan_range")
    assert isinstance(requirement, Requirement)
    target = RangeTarget(min=q(low, "degree"), max=q(high, "degree"))
    return apply_update(version, registry, requirement.model_copy(update={"target": target}))


def stale(version: ProjectVersion) -> set[str]:
    """The stale artefacts, as ``<component>/<file>``."""
    return {key for key, a in artefacts(version).items() if is_artefact_stale(version, a.id)}


def sha(version: ProjectVersion, key: str) -> object:
    """The ``sha256`` of the artefact ``<component>/<file>``."""
    return artefacts(version)[key].parameters["sha256"].value
