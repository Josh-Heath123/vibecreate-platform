"""UpdateEdge and the ``linked`` helper."""

from __future__ import annotations

from vibecreate.core.model.changes import (
    ApplyResult,
    ChangeSet,
    UpdateEdge,
    apply_change_set,
    describe,
    diff,
    parse_change_set,
)
from vibecreate.core.model.edges import Edge
from vibecreate.core.model.nodes import Artefact, Function
from vibecreate.core.model.project import ProjectVersion, linked
from vibecreate.core.packs.registry import PackRegistry

EDGE_ID = "edg_art__generated_from__fn_a"


def provenance(input_version: int | None = 1, target: str = "fn_a") -> Edge:
    return Edge(
        id=EDGE_ID,
        type="generated_from",
        source="art_x",
        target=target,
        input_version=input_version,
    )


def version() -> ProjectVersion:
    return ProjectVersion(
        project_id="p",
        version=3,
        nodes=(
            Artefact(id="art_x", name="x", path="x", media_type="text/plain", updated_in=2),
            Function(id="fn_a", name="A", updated_in=2),
            Function(id="fn_b", name="B", updated_in=1),
        ),
        edges=(
            provenance(),
            Edge(id="edg_2", type="derived_from", source="fn_b", target="fn_a"),
            Edge(id="edg_3", type="derived_from", source="art_x", target="fn_a"),
            Edge(id="edg_4", type="depends_on", source="fn_b", target="fn_gone"),
        ),
    )


def update(edge: Edge) -> ChangeSet:
    return ChangeSet(
        id="cs_edge",
        author="pack",
        summary="refresh",
        operations=(UpdateEdge(edge=edge, reason="input changed"),),
    )


def apply(edge: Edge) -> ApplyResult:
    return apply_change_set(version(), update(edge), PackRegistry(strict=True))


def test_update_edge_replaces_the_input_version_without_stamping_nodes() -> None:
    before = version()
    result = apply(provenance(input_version=2))

    assert result.version is not None
    assert result.version.version == 4
    (edge,) = [e for e in result.version.edges if e.id == EDGE_ID]
    assert edge.input_version == 2
    assert [n.updated_in for n in result.version.nodes] == [n.updated_in for n in before.nodes]
    (changed,) = diff(before, result.version).changed_edges
    assert [(c.path, c.before, c.after) for c in changed.changes] == [(("input_version",), 1, 2)]


def test_an_unchanged_edge_is_a_noop() -> None:
    result = apply(provenance())

    assert result.version == version()
    assert [(f.code, f.node_ids) for f in result.findings] == [
        ("change.noop", (EDGE_ID,)),
        ("edge.dangling", ("edg_4", "fn_gone")),  # already there; not new
    ]
    assert result.new_errors == ()


def test_the_edge_identity_cannot_change() -> None:
    retargeted = apply(provenance(target="fn_b"))
    retyped = apply(provenance().model_copy(update={"type": "derived_from"}))

    assert retargeted.version is None and retyped.version is None
    assert [f.code for f in retargeted.new_errors] == ["change.edge_identity_changed"]
    assert [f.code for f in retyped.new_errors] == ["change.edge_identity_changed"]


def test_an_invalid_input_version_is_rejected() -> None:
    missing = apply(provenance(input_version=None))
    raw = update(provenance()).model_dump(mode="json")
    raw["operations"][0]["edge"]["input_version"] = -1

    assert missing.version is None
    assert [f.code for f in missing.new_errors] == ["edge.input_version_missing"]
    parsed = parse_change_set(raw)
    assert isinstance(parsed, list) and [f.code for f in parsed] == ["schema.invalid"]


def test_a_missing_edge_cannot_be_updated() -> None:
    result = apply(provenance().model_copy(update={"id": "edg_nothing"}))

    assert [f.code for f in result.new_errors] == ["change.edge_missing"]


def test_parse_and_describe_update_edge() -> None:
    change_set = update(provenance(input_version=4))
    parsed = parse_change_set(change_set.model_dump_json())

    assert parsed == change_set
    assert describe(change_set, version()).splitlines() == [
        f'~ Edge {EDGE_ID}: art_x "x" --generated_from--> fn_a "A" (input version 4) '
        "-- input changed",
        "  ~ art_x -generated_from-> fn_a.input_version: 1 -> 4",
    ]


def test_linked_follows_one_edge_type_in_either_direction_in_id_order() -> None:
    v = version()

    assert [n.id for n in linked(v, "fn_a", "derived_from", "in")] == ["art_x", "fn_b"]
    assert [n.id for n in linked(v, "art_x", "derived_from")] == ["fn_a"]
    assert [n.id for n in linked(v, "art_x", "generated_from")] == ["fn_a"]
    assert linked(v, "fn_a", "derived_from") == ()
    assert linked(v, "fn_b", "depends_on") == ()  # the target does not exist
