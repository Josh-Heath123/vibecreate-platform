"""Helpers for tests that change a reference product and run the enclosure generator."""

from __future__ import annotations

from vibecreate.core.jobs.runner import JobRunner
from vibecreate.core.model.changes import ApplyResult, ChangeSet, UpdateNode, apply_change_set
from vibecreate.core.model.nodes import Artefact, Parameter, ParameterValue, Process
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.generate import run_generator
from vibecreate.core.packs.registry import PackRegistry
from vibecreate.core.storage.artefacts import ArtefactStore
from vibecreate.packs.mechanical.enclosure import NAME as ENCLOSURE


def update(
    version: ProjectVersion, registry: PackRegistry, node_id: str, **values: ParameterValue
) -> ProjectVersion:
    """Apply a change set that sets parameters on one node; fail on any new error."""
    node = version.node(node_id)
    assert node is not None, node_id
    parameters = {**node.parameters, **{k: Parameter(value=v) for k, v in values.items()}}
    changed = node.model_copy(update={"parameters": parameters})
    result = apply_change_set(
        version,
        ChangeSet(
            id=f"cs_set_{node_id}",
            author="user",
            summary=f"set {', '.join(values)} on {node_id}",
            operations=(UpdateNode(node=changed, reason="test"),),
        ),
        registry,
    )
    assert result.version is not None, result.new_errors
    return result.version


def use_profile(version: ProjectVersion, registry: PackRegistry, profile: str) -> ProjectVersion:
    """Point every print process at ``profile``."""
    for process in [n for n in version.nodes if isinstance(n, Process)]:
        version = update(version, registry, process.id, printer_profile=profile)
    return version


def generate(
    version: ProjectVersion,
    registry: PackRegistry,
    runner: JobRunner,
    store: ArtefactStore,
    target_id: str = "cmp_base",
) -> ApplyResult:
    """Run the enclosure generator and apply its change set."""
    change_set = run_generator(version, registry, ENCLOSURE, target_id, runner, store)
    assert isinstance(change_set, ChangeSet), change_set
    return apply_change_set(version, change_set, registry)


def artefacts(version: ProjectVersion) -> dict[str, Artefact]:
    """The version's artefacts, keyed by ``<component it represents>/<file>``."""
    nodes = version.nodes_by_id()
    return {
        f"{e.target}/{a.parameters['file'].value}": a
        for e in version.edges
        if e.type == "represents" and isinstance(a := nodes[e.source], Artefact)
    }
