"""run_generator with a toy generator: change sets, provenance, regeneration, failures."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from fixtures.builders import apply_all, params, q
from vibecreate.core.jobs.runner import FakeJobRunner, JobResult, JobSpec
from vibecreate.core.model.changes import (
    AddEdge,
    AddNode,
    ChangeSet,
    UpdateEdge,
    UpdateNode,
    apply_change_set,
    describe,
)
from vibecreate.core.model.dependencies import is_artefact_stale
from vibecreate.core.model.frozen import FrozenDict
from vibecreate.core.model.nodes import Artefact, Component, Function
from vibecreate.core.model.project import ProjectVersion, validate
from vibecreate.core.model.units import Quantity
from vibecreate.core.packs.generate import artefact_id, run_generator
from vibecreate.core.packs.generators import ArtefactDraft, GeneratorInputs, GeneratorSpec
from vibecreate.core.packs.registry import PackRegistry, PropertySpec, RegistryError
from vibecreate.core.storage import LocalArtefactStore
from vibecreate.core.validation.findings import Finding, error

SIZE = PropertySpec(kind="quantity", dimension="length")


def read(version: ProjectVersion, target_id: str) -> GeneratorInputs[float] | list[Finding]:
    node = version.node(target_id)
    if not isinstance(node, Component) or "size" not in node.parameters:
        return [error("toy.no_size", f"{target_id} has no size", target_id)]
    size = node.parameters["size"].value
    assert isinstance(size, Quantity)
    return GeneratorInputs(
        values=size.to_pint().to("mm").magnitude, read=frozenset({target_id, "fn_hold"})
    )


def job(inputs: GeneratorInputs[float]) -> JobSpec:
    return JobSpec(
        image="toy", command=("make",), inputs=FrozenDict({"size": str(inputs.values).encode()})
    )


def artefacts(inputs: GeneratorInputs[float], result: JobResult) -> list[ArtefactDraft]:
    target = next(n for n in sorted(inputs.read) if n.startswith("cmp_"))
    return [
        ArtefactDraft(
            file="part.txt",
            media_type="text/plain",
            node_id=target,
            values=FrozenDict({"length": q(inputs.values, "mm")}),
        )
    ]


TOY = GeneratorSpec(read=read, job=job, artefacts=artefacts)


def make(spec: JobSpec) -> dict[str, bytes]:
    return {"part.txt": b"size " + spec.inputs["size"], "extra.log": b"ignored"}


@pytest.fixture
def toy_registry() -> PackRegistry:
    registry = PackRegistry(strict=True)
    pack = registry.for_pack("toy")
    pack.component_kind("toy.part", {"size": SIZE})
    pack.generator("toy.part", TOY)
    return registry


@pytest.fixture
def toy(toy_registry: PackRegistry) -> ProjectVersion:
    nodes = [
        Function(id="fn_hold", name="Hold"),
        Component(id="cmp_part", name="Part", kind="toy.part", parameters=params(size=q(2, "cm"))),
    ]
    change_set = ChangeSet(
        id="cs_toy",
        author="user",
        summary="toy",
        operations=tuple(AddNode(node=n, reason="toy") for n in nodes),
    )
    return apply_all("toy", [change_set], toy_registry)[-1]


@pytest.fixture
def store(tmp_path: Path) -> LocalArtefactStore:
    return LocalArtefactStore(tmp_path)


def generate(
    version: ProjectVersion,
    registry: PackRegistry,
    store: LocalArtefactStore,
    runner: FakeJobRunner | None = None,
) -> ChangeSet | list[Finding]:
    return run_generator(
        version, registry, "toy.part", "cmp_part", runner or FakeJobRunner(make), store
    )


def test_registering_a_generator_twice_is_an_error(toy_registry: PackRegistry) -> None:
    registered = toy_registry.generator("toy.part")
    assert registered is not None and registered.pack == "toy" and registered.spec is TOY
    assert PackRegistry().generator("toy.part") is None
    with pytest.raises(RegistryError, match=r"generator 'toy\.part' is already registered"):
        toy_registry.for_pack("other").generator("toy.part", TOY)


def test_run_generator_returns_a_change_set_it_does_not_apply(
    toy: ProjectVersion, toy_registry: PackRegistry, store: LocalArtefactStore
) -> None:
    change_set = generate(toy, toy_registry, store)

    assert isinstance(change_set, ChangeSet)
    assert change_set.author == "pack"
    art_id = artefact_id("toy.part", "cmp_part", "part.txt")
    assert art_id == "art_toy_part__cmp_part__part_txt"
    add, *edges = change_set.operations
    assert isinstance(add, AddNode) and isinstance(add.node, Artefact)
    artefact = add.node
    assert artefact.id == art_id
    assert artefact.media_type == "text/plain"
    assert artefact.source == "pack"
    assert store.get(artefact.path) == b"size 20.0"
    assert artefact.path.endswith(".txt")
    assert {k: v.value for k, v in artefact.parameters.items()} == {
        "length": q(20, "mm"),
        "sha256": artefact.path.removesuffix(".txt"),
        "file": "part.txt",
    }
    assert all(isinstance(e, AddEdge) for e in edges)
    added = [e.edge for e in edges if isinstance(e, AddEdge)]
    assert [(e.type, e.source, e.target, e.input_version) for e in added] == [
        ("represents", art_id, "cmp_part", None),
        ("generated_from", art_id, "cmp_part", 1),
        ("generated_from", art_id, "fn_hold", 1),
    ]
    assert toy.node(art_id) is None  # nothing was applied


def test_regenerating_after_a_change_updates_the_same_artefact(
    toy: ProjectVersion, toy_registry: PackRegistry, store: LocalArtefactStore
) -> None:
    first = generate(toy, toy_registry, store)
    assert isinstance(first, ChangeSet)
    v1 = apply_change_set(toy, first, toy_registry).version
    assert v1 is not None
    art_id = artefact_id("toy.part", "cmp_part", "part.txt")
    old = v1.node(art_id)
    assert isinstance(old, Artefact)
    old_sha = old.parameters["sha256"].value
    assert not is_artefact_stale(v1, art_id)

    part = v1.node("cmp_part")
    assert isinstance(part, Component)
    bigger = part.model_copy(update={"parameters": params(size=q(3, "cm"))})
    resize = ChangeSet(
        id="cs_resize",
        author="user",
        summary="bigger",
        operations=(UpdateNode(node=bigger, reason="bigger"),),
    )
    v2 = apply_change_set(v1, resize, toy_registry).version
    assert v2 is not None
    assert is_artefact_stale(v2, art_id)

    second = generate(v2, toy_registry, store)
    assert isinstance(second, ChangeSet)
    edge_id = f"edg_{art_id}__generated_from__cmp_part"
    ops = [
        (type(op).__name__, op.edge.id if isinstance(op, UpdateEdge) else None)
        for op in second.operations
    ]
    # The artefact is updated; only the edge whose input changed gets a new input_version.
    assert ops == [("UpdateNode", None), ("UpdateEdge", edge_id)]
    assert f"{art_id} -generated_from-> cmp_part.input_version: 1 -> 3" in describe(second, v2)
    v3 = apply_change_set(v2, second, toy_registry).version
    assert v3 is not None
    artefact = v3.node(art_id)
    assert isinstance(artefact, Artefact)
    assert artefact.parameters["sha256"].value != old_sha
    assert artefact.parameters["length"].value == q(30, "mm")
    assert not is_artefact_stale(v3, art_id)
    assert validate(v3, toy_registry) == []


def test_each_artefact_is_generated_from_its_own_inputs(
    toy: ProjectVersion, toy_registry: PackRegistry, store: LocalArtefactStore
) -> None:
    def part_only(inputs: GeneratorInputs[float], result: JobResult) -> list[ArtefactDraft]:
        return [replace(d, inputs=frozenset({"cmp_part"})) for d in artefacts(inputs, result)]

    toy_registry.for_pack("toy").generator("toy.own", replace(TOY, artefacts=part_only))

    change_set = run_generator(toy, toy_registry, "toy.own", "cmp_part", FakeJobRunner(make), store)

    assert isinstance(change_set, ChangeSet)
    added = [op.edge for op in change_set.operations if isinstance(op, AddEdge)]
    assert [(e.type, e.target) for e in added] == [
        ("represents", "cmp_part"),
        ("generated_from", "cmp_part"),  # not fn_hold, which was read but not used
    ]


def test_regenerating_an_unchanged_model_changes_nothing(
    toy: ProjectVersion, toy_registry: PackRegistry, store: LocalArtefactStore
) -> None:
    first = generate(toy, toy_registry, store)
    assert isinstance(first, ChangeSet)
    v1 = apply_change_set(toy, first, toy_registry).version
    assert v1 is not None

    again = generate(v1, toy_registry, store)
    assert isinstance(again, ChangeSet)
    result = apply_change_set(v1, again, toy_registry)

    assert [type(op).__name__ for op in again.operations] == ["UpdateNode"]
    assert result.version is v1  # an all-no-op change set creates no version


def codes(findings: ChangeSet | list[Finding]) -> list[str]:
    assert isinstance(findings, list)
    return [f.code for f in findings]


OK = JobResult(exit_code=0, stdout="", stderr="", outputs=FrozenDict(), duration_s=1.0)


@pytest.mark.parametrize(
    ("result", "code"),
    [
        (replace(OK, exit_code=None, timed_out=True, error="timed out after 1 s"), "timed_out"),
        (replace(OK, error="output exceeds 10 bytes"), "output_rejected"),
        (replace(OK, exit_code=1, stderr="Traceback: boom"), "job_failed"),
        (OK, "output_missing"),
    ],
)
def test_job_failures_become_findings(
    toy: ProjectVersion,
    toy_registry: PackRegistry,
    store: LocalArtefactStore,
    result: JobResult,
    code: str,
) -> None:
    findings = generate(toy, toy_registry, store, FakeJobRunner(lambda s: result))

    assert codes(findings) == [f"generator.{code}"]
    assert isinstance(findings, list) and findings[0].node_ids == ("cmp_part",)
    if code == "job_failed":
        assert "boom" in findings[0].message


def test_unknown_generator_and_target(
    toy: ProjectVersion, toy_registry: PackRegistry, store: LocalArtefactStore
) -> None:
    runner = FakeJobRunner(make)

    assert codes(run_generator(toy, toy_registry, "nope", "cmp_part", runner, store)) == [
        "generator.unknown"
    ]
    assert codes(run_generator(toy, toy_registry, "toy.part", "cmp_x", runner, store)) == [
        "generator.target_missing"
    ]
    assert codes(run_generator(toy, toy_registry, "toy.part", "fn_hold", runner, store)) == [
        "toy.no_size"
    ]
    assert runner.specs == []  # nothing ran


def bad_drafts(inputs: GeneratorInputs[float], result: JobResult) -> list[ArtefactDraft]:
    return [
        ArtefactDraft(file="part.txt", media_type="text/plain", node_id="cmp_elsewhere"),
        ArtefactDraft(file="part.txt", media_type="text/plain", node_id="fn_hold"),
        ArtefactDraft(
            file="part.txt",
            media_type="text/plain",
            node_id="cmp_part",
            values=FrozenDict({"sha256": "forged"}),
        ),
        ArtefactDraft(file="extra", media_type="text/plain", node_id="cmp_part"),
        ArtefactDraft(
            file="part.txt",
            media_type="text/plain",
            node_id="cmp_part",
            inputs=frozenset({"cmp_part", "cmp_unread"}),
        ),
        ArtefactDraft(
            file="part.txt", media_type="text/plain", node_id="cmp_part", inputs=frozenset()
        ),
    ]


def test_drafts_are_checked(
    toy: ProjectVersion, toy_registry: PackRegistry, store: LocalArtefactStore
) -> None:
    toy_registry.for_pack("toy").generator("toy.bad", replace(TOY, artefacts=bad_drafts))
    runner = FakeJobRunner(lambda s: {**make(s), "extra": b"x"})

    findings = run_generator(toy, toy_registry, "toy.bad", "cmp_part", runner, store)

    assert codes(findings) == ["generator.bad_draft"] * 6
    assert isinstance(findings, list)
    assert "cmp_elsewhere, which was not read" in findings[0].message
    assert "fn_hold, which is not a component" in findings[1].message
    assert "reserved values ['sha256']" in findings[2].message
    assert "has no extension" in findings[3].message
    assert "inputs that were not read: ['cmp_unread']" in findings[4].message
    assert "has no inputs" in findings[5].message
    assert list(store.root.iterdir()) == []  # nothing stored


def test_the_artefacts_step_may_report_findings_instead(
    toy: ProjectVersion, toy_registry: PackRegistry, store: LocalArtefactStore
) -> None:
    def failed(inputs: GeneratorInputs[float], result: JobResult) -> list[Finding]:
        return [error("toy.compile_failed", "the job built nothing", "cmp_part")]

    toy_registry.for_pack("toy").generator("toy.failing", replace(TOY, artefacts=failed))

    findings = run_generator(
        toy, toy_registry, "toy.failing", "cmp_part", FakeJobRunner(make), store
    )

    assert codes(findings) == ["toy.compile_failed"]
    assert list(store.root.iterdir()) == []  # nothing stored


def test_reading_an_unknown_node_is_an_error(
    toy: ProjectVersion, toy_registry: PackRegistry, store: LocalArtefactStore
) -> None:
    def reads_too_much(version: ProjectVersion, target: str) -> GeneratorInputs[float]:
        return GeneratorInputs(values=1.0, read=frozenset({target, "cmp_ghost"}))

    toy_registry.for_pack("toy").generator("toy.ghost", replace(TOY, read=reads_too_much))

    findings = run_generator(toy, toy_registry, "toy.ghost", "cmp_part", FakeJobRunner(make), store)

    assert codes(findings) == ["generator.bad_draft"]


def crash(inputs: GeneratorInputs[float]) -> JobSpec:
    raise RuntimeError("no image")


def test_a_crashing_generator_part_is_a_finding_unless_strict(
    toy: ProjectVersion, toy_registry: PackRegistry, store: LocalArtefactStore
) -> None:
    toy_registry.for_pack("toy").generator("toy.crash", replace(TOY, job=crash))
    with pytest.raises(RuntimeError, match="no image"):
        run_generator(toy, toy_registry, "toy.crash", "cmp_part", FakeJobRunner(make), store)

    toy_registry.strict = False
    findings = run_generator(toy, toy_registry, "toy.crash", "cmp_part", FakeJobRunner(make), store)

    assert isinstance(findings, list)
    assert [(f.code, f.rule) for f in findings] == [("pack.rule_failed", "toy:toy.crash.job")]
    assert findings[0].message == (
        "pack 'toy' generator 'toy.crash' job raised RuntimeError: no image"
    )
