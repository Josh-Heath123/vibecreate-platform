"""Edges: typed, directed relations between nodes, and the one table of edge-type rules.

Direction convention: an edge reads "source <type> target", for example
"component realises function". For a dependency-carrying edge type the **source depends on
the target**: when the target changes, the source may be stale.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

from vibecreate.core.model.ids import require_prefix
from vibecreate.core.model.nodes import NODE_TYPES

EdgeType = Literal[
    "satisfies",
    "realises",
    "part_of",
    "connects",
    "derived_from",
    "generated_from",
    "verifies",
    "references",
    "depends_on",
]


class Edge(BaseModel):
    """A directed relation ``source --type--> target`` between two nodes."""

    model_config = ConfigDict(frozen=True)

    id: str
    type: EdgeType
    source: str
    target: str

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        return require_prefix(value, "edge")


@dataclass(frozen=True)
class EdgeRule:
    """What an edge type means for the dependency walk and which node types it may link."""

    carries_dependency: bool
    sources: frozenset[str]
    targets: frozenset[str]

    def allows(self, source_type: str, target_type: str) -> bool:
        """Return True if this edge type may go from ``source_type`` to ``target_type``."""
        return source_type in self.sources and target_type in self.targets


def _types(*names: str) -> frozenset[str]:
    unknown = set(names) - NODE_TYPES
    if unknown:
        raise ValueError(f"unknown node types {sorted(unknown)}")
    return frozenset(names)


_ANY = NODE_TYPES

EDGE_RULES: dict[str, EdgeRule] = {
    # A function, subsystem or component meets a requirement; stale if the requirement changes.
    "satisfies": EdgeRule(
        True, _types("function", "subsystem", "component"), _types("requirement")
    ),
    # A subsystem or component realises a function; it is stale if the function changes.
    "realises": EdgeRule(True, _types("subsystem", "component"), _types("function")),
    # Hierarchy only: a part does not become stale because its parent changes.
    "part_of": EdgeRule(
        False,
        _types("function", "subsystem", "component"),
        _types("function", "subsystem", "component"),
    ),
    # A logical link between components that has no modelled ports. Not a dependency.
    "connects": EdgeRule(False, _types("subsystem", "component"), _types("subsystem", "component")),
    "derived_from": EdgeRule(True, _ANY, _ANY),
    # An artefact is generated from model nodes (its provenance).
    "generated_from": EdgeRule(True, _types("artefact"), _ANY),
    "verifies": EdgeRule(
        True,
        _types("test"),
        _types("requirement", "function", "component", "connection", "artefact"),
    ),
    # Steps, tests, decisions, issues and constraints refer to the nodes they talk about.
    "references": EdgeRule(
        True, _types("instruction", "test", "decision", "issue", "constraint"), _ANY
    ),
    "depends_on": EdgeRule(True, _ANY, _ANY),
}
"""The rules for every edge type. This is the only place edge-type semantics are defined."""

DEPENDENCY_EDGE_TYPES: frozenset[str] = frozenset(
    name for name, rule in EDGE_RULES.items() if rule.carries_dependency
)
