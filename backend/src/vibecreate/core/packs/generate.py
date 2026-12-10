"""Run a registered generator and turn its output into a change set.

:func:`run_generator` reads the model through the generator, runs its job in a sandbox,
stores the output files by content hash and returns one change set that adds or updates
an Artefact node per file, with a ``represents`` edge to the component the file is a
model of and a ``generated_from`` edge (carrying ``input_version``) to every node the
file was made from: the draft's own ``inputs``, or everything the generator read. On a
later run, an existing ``generated_from`` edge whose input changed gets an ``UpdateEdge``
with the new ``input_version``; one to a node no longer read is removed. It
never applies the change set: that stays with
:func:`vibecreate.core.model.changes.apply_change_set`.

Artefact IDs are derived from the generator, the node a file belongs to and the file
name, so running the same generator again updates the same artefacts.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from pathlib import PurePosixPath

from vibecreate.core.jobs.runner import JobResult, JobRunner
from vibecreate.core.model.changes import (
    AddEdge,
    AddNode,
    ChangeSet,
    Operation,
    RemoveEdge,
    UpdateEdge,
    UpdateNode,
)
from vibecreate.core.model.edges import Edge
from vibecreate.core.model.ids import new_id
from vibecreate.core.model.nodes import Artefact, Component, Node, Parameter, Parameters
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.generators import ArtefactDraft, GeneratorInputs
from vibecreate.core.packs.registry import PackRegistry
from vibecreate.core.storage.artefacts import ArtefactStore
from vibecreate.core.validation.findings import Finding, error

SHA256 = "sha256"
"""Artefact parameter: the SHA-256 of the file's content."""
FILE = "file"
"""Artefact parameter: the file's name in the job's output (for example ``base.stl``)."""

RESERVED_VALUES = frozenset({SHA256, FILE})
_LOG_TAIL = 2000


def run_generator(
    version: ProjectVersion,
    registry: PackRegistry,
    name: str,
    target_id: str,
    runner: JobRunner,
    store: ArtefactStore,
) -> ChangeSet | list[Finding]:
    """Run generator ``name`` for ``target_id``; return a change set or why it failed.

    Failures are findings: ``generator.unknown``, ``generator.target_missing``, the
    generator's own read findings, ``generator.timed_out``, ``generator.output_rejected``,
    ``generator.job_failed``, ``generator.output_missing``, ``generator.bad_draft``,
    ``pack.rule_failed`` (a generator part that raised, unless the registry is strict)
    and whatever findings the generator's ``artefacts`` part reports instead of drafts.
    """
    generator = registry.generator(name)
    if generator is None:
        return [error("generator.unknown", f"generator {name!r} is not registered")]
    nodes = version.nodes_by_id()
    if target_id not in nodes:
        return [error("generator.target_missing", f"{name}: {target_id} does not exist")]
    spec = generator.spec

    def guarded[R](part: str, call: Callable[[], R]) -> R:
        try:
            return call()
        except Exception as exc:
            if registry.strict:
                raise
            finding = error(
                "pack.rule_failed",
                f"pack {generator.pack!r} generator {name!r} {part} raised "
                f"{type(exc).__name__}: {exc}",
                target_id,
                rule=f"{generator.pack}:{name}.{part}",
            )
            raise _Failed([finding]) from exc

    try:
        inputs = guarded("read", lambda: spec.read(version, target_id))
        if not isinstance(inputs, GeneratorInputs):
            return inputs
        unknown = sorted(inputs.read - nodes.keys())
        if unknown:
            return [error("generator.bad_draft", f"{name} read unknown nodes {unknown}", target_id)]
        job = guarded("job", lambda: spec.job(inputs))
        result = runner.run(job)
        failure = _job_failure(result, name, target_id)
        if failure is not None:
            return [failure]
        produced = guarded("artefacts", lambda: spec.artefacts(inputs, result))
    except _Failed as failed:
        return failed.findings
    reported = [f for f in produced if isinstance(f, Finding)]
    if reported:
        return reported
    drafts = [d for d in produced if isinstance(d, ArtefactDraft)]

    findings = _check_drafts(drafts, result, inputs, nodes, name, target_id)
    if findings:
        return findings
    operations: list[Operation] = []
    for draft in drafts:
        operations += _artefact_operations(version, store, name, draft, result, inputs)
    return ChangeSet(
        id=new_id("change_set"),
        author="pack",
        summary=f"Generate {name} for {target_id}",
        operations=tuple(operations),
    )


class _Failed(Exception):
    """A generator part raised; carries the ``pack.rule_failed`` finding."""

    def __init__(self, findings: list[Finding]) -> None:
        super().__init__(findings)
        self.findings = findings


def artefact_id(generator: str, node_id: str, file: str) -> str:
    """Return the stable ID of the artefact for ``file`` of ``node_id`` from ``generator``."""
    return f"art_{_slug(generator)}__{_slug(node_id)}__{_slug(file)}"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _job_failure(result: JobResult, name: str, target_id: str) -> Finding | None:
    if result.timed_out:
        return error("generator.timed_out", f"{name}: {result.error}", target_id)
    if result.error is not None:
        return error("generator.output_rejected", f"{name}: {result.error}", target_id)
    if result.exit_code != 0:
        tail = result.stderr[-_LOG_TAIL:]
        return error(
            "generator.job_failed",
            f"{name}: job exited with {result.exit_code}: {tail}",
            target_id,
        )
    return None


def _check_drafts(
    drafts: list[ArtefactDraft],
    result: JobResult,
    inputs: GeneratorInputs[object],
    nodes: Mapping[str, Node],
    name: str,
    target_id: str,
) -> list[Finding]:
    findings: list[Finding] = []
    for draft in drafts:
        if draft.file not in result.outputs:
            findings.append(
                error("generator.output_missing", f"{name}: no output {draft.file!r}", target_id)
            )
        if draft.node_id not in inputs.read:
            findings.append(
                error(
                    "generator.bad_draft",
                    f"{name}: {draft.file!r} belongs to {draft.node_id}, which was not read",
                    target_id,
                )
            )
        elif not isinstance(nodes.get(draft.node_id), Component):
            findings.append(
                error(
                    "generator.bad_draft",
                    f"{name}: {draft.file!r} belongs to {draft.node_id}, which is not a component",
                    target_id,
                )
            )
        outside = sorted((draft.inputs or frozenset()) - inputs.read)
        if outside:
            findings.append(
                error(
                    "generator.bad_draft",
                    f"{name}: {draft.file!r} lists inputs that were not read: {outside}",
                    target_id,
                )
            )
        elif draft.inputs is not None and not draft.inputs:
            findings.append(
                error("generator.bad_draft", f"{name}: {draft.file!r} has no inputs", target_id)
            )
        if RESERVED_VALUES & draft.values.keys():
            findings.append(
                error(
                    "generator.bad_draft",
                    f"{name}: {draft.file!r} sets reserved values "
                    f"{sorted(RESERVED_VALUES & draft.values.keys())}",
                    target_id,
                )
            )
        if not PurePosixPath(draft.file).suffix:
            findings.append(
                error("generator.bad_draft", f"{name}: {draft.file!r} has no extension", target_id)
            )
    return findings


def _artefact_operations(
    version: ProjectVersion,
    store: ArtefactStore,
    name: str,
    draft: ArtefactDraft,
    result: JobResult,
    inputs: GeneratorInputs[object],
) -> list[Operation]:
    nodes = version.nodes_by_id()
    extension = PurePosixPath(draft.file).suffix.removeprefix(".").lower()
    stored = store.put(result.outputs[draft.file], extension)
    art_id = artefact_id(name, draft.node_id, draft.file)
    owner = nodes[draft.node_id]
    values = {
        **draft.values,
        SHA256: stored.sha256,
        FILE: draft.file,
    }
    artefact = Artefact(
        id=art_id,
        name=draft.name or f"{draft.file} for {owner.name}",
        description=f"Generated by {name}",
        path=stored.key,
        media_type=draft.media_type,
        source="pack",
        parameters=Parameters({k: Parameter(value=v) for k, v in values.items()}),
    )
    reason = f"generated by {name}"
    operations: list[Operation] = [
        UpdateNode(node=artefact, reason=reason)
        if art_id in nodes
        else AddNode(node=artefact, reason=reason)
    ]

    represents = Edge(
        id=f"edg_{art_id}__represents__{draft.node_id}",
        type="represents",
        source=art_id,
        target=draft.node_id,
    )
    wanted = {
        node_id: Edge(
            id=f"edg_{art_id}__generated_from__{node_id}",
            type="generated_from",
            source=art_id,
            target=node_id,
            input_version=nodes[node_id].updated_in,
        )
        for node_id in sorted(inputs.read if draft.inputs is None else draft.inputs)
    }
    existing = {e.id: e for e in version.edges if e.source == art_id}
    updates: list[Operation] = []
    for edge in existing.values():
        if edge.type != "generated_from":
            continue
        new = wanted.get(edge.target)
        if new is None or new.id != edge.id:
            operations.append(RemoveEdge(edge_id=edge.id, reason=f"no longer an input; {reason}"))
        elif new != edge:
            updates.append(UpdateEdge(edge=new, reason=f"input changed; {reason}"))
    operations += updates
    if existing.get(represents.id) != represents:
        operations.append(AddEdge(edge=represents, reason=f"{art_id} is a model of it"))
    for edge in wanted.values():
        if edge.id not in existing or existing[edge.id].target != edge.target:
            operations.append(AddEdge(edge=edge, reason=f"input of {art_id}"))
    return operations
