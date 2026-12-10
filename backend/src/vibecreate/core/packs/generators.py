"""Generators: pack code that turns part of the model into files through a sandboxed job.

A pack registers a :class:`GeneratorSpec` with ``registrar.generator(name, spec)``. The
spec has three pure parts:

- ``read(version, target_id)`` collects what the job needs from the model and the IDs of
  every node it read (the artefacts' provenance), or returns findings for anything
  missing;
- ``job(inputs)`` turns those inputs into a :class:`~vibecreate.core.jobs.runner.JobSpec`;
- ``artefacts(inputs, result)`` says which output files become Artefact nodes, which node
  each belongs to, which of the read nodes each was made from, and the values (for
  example a bounding box) to record on them. It gets the inputs too, so which node a
  file belongs to never comes from the sandboxed job. It may instead return findings,
  when a job that ran to completion reports that its work failed (for example a
  compile error), so the failure is reported in the pack's own terms.

:func:`vibecreate.core.packs.generate.run_generator` runs the three in order. Core finds
generators by name and never imports a pack.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from vibecreate.core.jobs.runner import JobResult, JobSpec, check_relative_name
from vibecreate.core.model.frozen import FrozenDict
from vibecreate.core.model.nodes import ParameterValue
from vibecreate.core.validation.findings import Finding

if TYPE_CHECKING:
    from vibecreate.core.model.project import ProjectVersion


@dataclass(frozen=True)
class GeneratorInputs[T]:
    """What a generator read: its input values and the IDs of every node it read."""

    values: T
    read: frozenset[str]


@dataclass(frozen=True)
class ArtefactDraft:
    """One output file that becomes an Artefact node.

    ``file`` is its path in the job's output; ``node_id`` is the node the file belongs
    to (the component it is a model of). ``values`` are recorded as the artefact's
    parameters; physical values must be quantities. ``inputs`` are the nodes this file
    was made from, a subset of what the read step returned; ``None`` means all of it.
    The artefact's ``generated_from`` edges go to these nodes only, so a change to a
    node one file did not use leaves that file fresh.
    """

    file: str
    media_type: str
    node_id: str
    name: str = ""
    values: FrozenDict[str, ParameterValue] = field(default_factory=FrozenDict)
    inputs: frozenset[str] | None = None

    def __post_init__(self) -> None:
        check_relative_name(self.file)


@dataclass(frozen=True)
class GeneratorSpec[T]:
    """The three pure parts of a generator (see the module docstring)."""

    read: Callable[[ProjectVersion, str], GeneratorInputs[T] | list[Finding]]
    job: Callable[[GeneratorInputs[T]], JobSpec]
    artefacts: Callable[[GeneratorInputs[T], JobResult], list[ArtefactDraft] | list[Finding]]
    description: str = ""


@dataclass(frozen=True)
class RegisteredGenerator:
    """A generator with the pack that registered it."""

    pack: str
    name: str
    spec: GeneratorSpec[Any]
