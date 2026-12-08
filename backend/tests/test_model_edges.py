from typing import get_args

import pytest
from pydantic import ValidationError

from vibecreate.core.model.edges import DEPENDENCY_EDGE_TYPES, EDGE_RULES, Edge, EdgeType


def test_every_edge_type_has_exactly_one_rule() -> None:
    assert set(EDGE_RULES) == set(get_args(EdgeType))


def test_dependency_edge_types_come_from_the_rule_table() -> None:
    assert {
        "satisfies",
        "realises",
        "derived_from",
        "generated_from",
        "verifies",
        "references",
        "depends_on",
    } == DEPENDENCY_EDGE_TYPES


@pytest.mark.parametrize(
    ("edge_type", "source", "target", "allowed"),
    [
        ("realises", "component", "function", True),
        ("realises", "function", "component", False),
        ("verifies", "test", "requirement", True),
        ("verifies", "instruction", "requirement", False),
        ("generated_from", "artefact", "component", True),
        ("generated_from", "component", "artefact", False),
        ("satisfies", "component", "requirement", True),
        ("part_of", "component", "subsystem", True),
        ("part_of", "requirement", "subsystem", False),
    ],
)
def test_edge_rules_allow_only_listed_node_types(
    edge_type: str, source: str, target: str, allowed: bool
) -> None:
    assert EDGE_RULES[edge_type].allows(source, target) is allowed


def test_edge_id_and_type_are_checked() -> None:
    with pytest.raises(ValidationError, match="not a valid edge ID"):
        Edge(id="cmp_x", type="depends_on", source="cmp_a", target="cmp_b")
    with pytest.raises(ValidationError):
        Edge.model_validate({"id": "edg_x", "type": "likes", "source": "a", "target": "b"})
