"""Node types of the project model: the typed vertices of the engineering graph.

Every node is immutable. Pack-extensible fields (``Component.kind``, ``Process.kind`` and
``Port.port_type``) are plain strings checked against the pack registry by
:func:`vibecreate.core.model.project.validate`, never enums of product-specific values.
Relations between nodes are :class:`~vibecreate.core.model.edges.Edge` objects, not fields.
"""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from vibecreate.core.model.ids import require_prefix
from vibecreate.core.model.units import Quantity

Source = Literal["user", "ai", "pack"]
Status = Literal["proposed", "auto_checked", "approved", "verified"]
Domain = Literal["mechanical", "electrical", "data"]
Comparison = Literal["<", "<=", "==", ">=", ">"]

ParameterValue = Quantity | bool | int | float | str
"""A parameter value: a quantity with units, or a plain bool, number or string.

Plain numbers are for dimensionless values (counts, ratios); physical values must be
quantities.
"""


class Parameter(BaseModel):
    """A named value owned by a node, possibly derived from other values."""

    model_config = ConfigDict(frozen=True)

    name: str
    value: ParameterValue
    derived: bool = False
    expression: str | None = None
    """Free text in v0; not evaluated."""


class Port(BaseModel):
    """A typed connection point on a component."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    port_type: str
    """Registered by a pack, for example ``<domain>.<interface>``."""
    domain: Domain
    properties: dict[str, Parameter] = {}

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        return require_prefix(value, "port")

    @model_validator(mode="after")
    def _check_property_names(self) -> Self:
        _check_names(self.properties)
        return self


class NodeBase(BaseModel):
    """Fields common to every node."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    description: str = ""
    parameters: dict[str, Parameter] = {}
    source: Source = "user"
    status: Status = "proposed"

    @model_validator(mode="after")
    def _check_node(self) -> Self:
        require_prefix(self.id, _ID_KIND[type(self).__name__])
        _check_names(self.parameters)
        return self


class Requirement(NodeBase):
    """A measurable need. ``target`` and ``comparison`` are given together or not at all."""

    type: Literal["requirement"] = "requirement"
    text: str
    target: Quantity | None = None
    comparison: Comparison | None = None

    @model_validator(mode="after")
    def _check_target(self) -> Self:
        if (self.target is None) != (self.comparison is None):
            raise ValueError("target and comparison must be given together")
        return self


class Function(NodeBase):
    """What the product must do, independent of how."""

    type: Literal["function"] = "function"


class Subsystem(NodeBase):
    """A grouping of components that realises functions."""

    type: Literal["subsystem"] = "subsystem"


class Component(NodeBase):
    """Anything that becomes a physical or software part."""

    type: Literal["component"] = "component"
    kind: str
    ports: list[Port] = []

    def port(self, port_id: str) -> Port | None:
        """Return this component's port with ``port_id``, or None."""
        return next((p for p in self.ports if p.id == port_id), None)


class Connection(NodeBase):
    """A typed link between two ports (on any components). Order of the ports is not meaningful."""

    type: Literal["connection"] = "connection"
    port_a: str
    port_b: str
    connection_type: str


class Constraint(NodeBase):
    """A rule linking parameters. Text only in v0."""

    type: Literal["constraint"] = "constraint"
    text: str


class Artefact(NodeBase):
    """A generated file with provenance: the node IDs and versions it was generated from."""

    type: Literal["artefact"] = "artefact"
    path: str
    media_type: str
    inputs: dict[str, int] = {}


class Process(NodeBase):
    """How a component is made or obtained. ``kind`` is registered by a pack."""

    type: Literal["process"] = "process"
    kind: str


class Instruction(NodeBase):
    """An ordered build-guide step. What it refers to is expressed by ``references`` edges."""

    type: Literal["instruction"] = "instruction"
    order: int = Field(ge=1)
    text: str


class Test(NodeBase):
    """A check. What it verifies is expressed by ``verifies`` edges."""

    __test__ = False  # not a pytest test class

    type: Literal["test"] = "test"
    text: str


class Decision(NodeBase):
    """Recorded rationale, with the alternatives considered."""

    type: Literal["decision"] = "decision"
    choice: str
    rationale: str
    alternatives: list[str] = []


class Issue(NodeBase):
    """An open risk or unresolved question."""

    type: Literal["issue"] = "issue"
    text: str
    severity: Literal["low", "medium", "high"]


Node = Annotated[
    Requirement
    | Function
    | Subsystem
    | Component
    | Connection
    | Constraint
    | Artefact
    | Process
    | Instruction
    | Test
    | Decision
    | Issue,
    Field(discriminator="type"),
]
"""Any node, discriminated by its ``type`` field."""

NODE_CLASSES: dict[str, type[NodeBase]] = {
    "requirement": Requirement,
    "function": Function,
    "subsystem": Subsystem,
    "component": Component,
    "connection": Connection,
    "constraint": Constraint,
    "artefact": Artefact,
    "process": Process,
    "instruction": Instruction,
    "test": Test,
    "decision": Decision,
    "issue": Issue,
}
"""Node class for each node ``type`` value."""

NODE_TYPES: frozenset[str] = frozenset(NODE_CLASSES)

_ID_KIND: dict[str, str] = {cls.__name__: type_ for type_, cls in NODE_CLASSES.items()}


def _check_names(parameters: dict[str, Parameter]) -> None:
    for key, parameter in parameters.items():
        if key != parameter.name:
            raise ValueError(f"parameter key {key!r} does not match its name {parameter.name!r}")
