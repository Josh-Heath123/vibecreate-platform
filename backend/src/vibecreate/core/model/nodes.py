"""Node types of the project model: the typed vertices of the engineering graph.

Every node is deeply immutable: sequences are tuples and mappings are
:class:`~vibecreate.core.model.frozen.FrozenDict`. Pack-extensible fields
(``Component.kind``, ``Process.kind``, ``Port.port_type``, ``Connection.connection_type``
and ``Net.net_type``) are plain strings checked against the pack registry by
:func:`vibecreate.core.model.project.validate`, never enums of product-specific values.
Relations between nodes are :class:`~vibecreate.core.model.edges.Edge` objects, not fields.
"""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from vibecreate.core.model.frozen import FrozenDict
from vibecreate.core.model.ids import require_prefix
from vibecreate.core.model.units import Quantity, same_dimension

Source = Literal["user", "ai", "pack"]
Status = Literal["proposed", "auto_checked", "approved", "verified"]
Domain = Literal["mechanical", "electrical", "data"]
Comparison = Literal["lt", "le", "eq", "ge", "gt"]


class QuantityRange(BaseModel):
    """A closed range of quantities, ``min..max``: for example a servo's commanded travel.

    Both bounds are required. They must have the same dimension and ``min <= max``
    (compared through pint); a range that breaks this still parses, so that validation
    can report it as ``parameter.range_invalid`` (see :meth:`problem`). JSON:
    ``{"min": {"value": .., "unit": ..}, "max": {...}}``.
    """

    model_config = ConfigDict(frozen=True)

    min: Quantity
    max: Quantity

    def problem(self) -> str | None:
        """Why this range is invalid, or None if it is valid."""
        if not same_dimension(self.min, self.max):
            return f"{self.min} and {self.max} have different dimensions"
        if self.min.to_pint() > self.max.to_pint():
            return f"min {self.min} is greater than max {self.max}"
        return None

    def __str__(self) -> str:
        return f"{self.min}..{self.max}"


ParameterValue = Quantity | QuantityRange | bool | int | float | str
"""A parameter value: a quantity with units, a range of quantities, or a plain bool,
number or string.

Plain numbers are for dimensionless values (counts, ratios); physical values must be
quantities.
"""


class Parameter(BaseModel):
    """A value owned by a node or a port, possibly derived from other values.

    A parameter has no name of its own: the key it is stored under is its name.
    """

    model_config = ConfigDict(frozen=True)

    value: ParameterValue
    derived: bool = False
    expression: str | None = None
    """Free text in v0; not evaluated."""


Parameters = FrozenDict[str, Parameter]
"""Parameters or port properties, keyed by name."""


class Port(BaseModel):
    """A typed connection point on a component. Its domain comes from its registered type."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    port_type: str
    """Registered by a pack, for example ``<domain>.<interface>``."""
    properties: Parameters = Parameters()

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        return require_prefix(value, "port")


class NodeBase(BaseModel):
    """Fields common to every node."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    description: str = ""
    parameters: Parameters = Parameters()
    source: Source = "user"
    status: Status = "proposed"
    created_in: int = Field(default=0, ge=0)
    """Version that added this node. Stamped by ``apply_change_set``; input is ignored."""
    updated_in: int = Field(default=0, ge=0)
    """Version that last added or updated this node. Stamped like ``created_in``."""

    @model_validator(mode="after")
    def _check_node(self) -> Self:
        require_prefix(self.id, _ID_KIND[type(self).__name__])
        return self


class Subject(BaseModel):
    """The value a requirement is about: a node parameter, or a port property of a node."""

    model_config = ConfigDict(frozen=True)

    node_id: str
    parameter: str | None = None
    port_id: str | None = None
    property: str | None = None

    @model_validator(mode="after")
    def _check_form(self) -> Self:
        by_parameter = self.parameter is not None
        by_port = self.port_id is not None and self.property is not None
        if by_parameter == by_port or (self.port_id is None) != (self.property is None):
            raise ValueError("give either parameter, or port_id and property")
        return self

    def __str__(self) -> str:
        if self.parameter is not None:
            return f"{self.node_id}.{self.parameter}"
        return f"{self.node_id}.{self.port_id}.{self.property}"


_COMPARISON_SYMBOLS: dict[str, str] = {"lt": "<", "le": "<=", "eq": "==", "ge": ">=", "gt": ">"}


class ValueTarget(BaseModel):
    """A target value and how the subject value must compare to it."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["value"] = "value"
    value: Quantity
    comparison: Comparison

    def __str__(self) -> str:
        return f"{_COMPARISON_SYMBOLS[self.comparison]} {self.value}"


class RangeTarget(BaseModel):
    """A target range; either bound may be open. Bounds are inclusive."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["range"] = "range"
    min: Quantity | None = None
    max: Quantity | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> Self:
        if self.min is None and self.max is None:
            raise ValueError("a range needs min, max or both")
        if self.min is not None and self.max is not None:
            low, high = self.min.to_pint(), self.max.to_pint()
            if low.dimensionality != high.dimensionality:
                raise ValueError("min and max must have the same dimension")
            if low > high:
                raise ValueError("min must not be greater than max")
        return self

    def __str__(self) -> str:
        low = str(self.min) if self.min is not None else ""
        high = str(self.max) if self.max is not None else ""
        return f"{low} .. {high}".strip()


Target = Annotated[ValueTarget | RangeTarget, Field(discriminator="kind")]


class Requirement(NodeBase):
    """A measurable need: text, and optionally the value it is about and its target."""

    type: Literal["requirement"] = "requirement"
    text: str
    subject: Subject | None = None
    target: Target | None = None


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
    ports: tuple[Port, ...] = ()

    def port(self, port_id: str) -> Port | None:
        """Return this component's port with ``port_id``, or None."""
        return next((p for p in self.ports if p.id == port_id), None)


class Connection(NodeBase):
    """A typed link between two ports (on any components). Order of the ports is not meaningful."""

    type: Literal["connection"] = "connection"
    port_a: str
    port_b: str
    connection_type: str


class NetMember(BaseModel):
    """One port on a net and, if the net type declares roles, the role it plays there.

    Role names are local to the net type and registered with it (ADR-0009).
    """

    model_config = ConfigDict(frozen=True)

    port_id: str
    role: str | None = None


class Net(NodeBase):
    """A typed link between two or more ports, such as a bus or a power rail."""

    type: Literal["net"] = "net"
    net_type: str
    members: tuple[NetMember, ...] = Field(min_length=2)

    @property
    def port_ids(self) -> tuple[str, ...]:
        """The member port IDs, in member order."""
        return tuple(m.port_id for m in self.members)

    def ports_with_role(self, role: str) -> tuple[str, ...]:
        """The IDs of the member ports that play ``role``, in member order."""
        return tuple(m.port_id for m in self.members if m.role == role)

    def role_of(self, port_id: str) -> str | None:
        """The role of member port ``port_id`` (None if it has none or is not a member)."""
        return next((m.role for m in self.members if m.port_id == port_id), None)


class Constraint(NodeBase):
    """A rule linking parameters. Text only in v0."""

    type: Literal["constraint"] = "constraint"
    text: str


class Artefact(NodeBase):
    """A generated file. Its provenance is its ``generated_from`` edges."""

    type: Literal["artefact"] = "artefact"
    path: str
    media_type: str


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
    alternatives: tuple[str, ...] = ()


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
    | Net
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
    "net": Net,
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
