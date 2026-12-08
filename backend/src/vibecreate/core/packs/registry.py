"""The pack registry: what capability packs register with the core.

The registry ships empty. Packs call its ``register_*`` methods from their ``register``
function (see docs/pack-interface.md); the model validator reads it back.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from vibecreate.core.model.nodes import Domain, Port
from vibecreate.core.model.units import DIMENSIONS
from vibecreate.core.validation.findings import Finding

CompatibilityRule = Callable[[Port, Port], list[Finding]]
"""Checks a pair of connected ports and returns findings (empty if fine).

Every rule is called for every connection whose port types are registered, with the ports
in the order the connection lists them; a rule ignores pairs it is not about.
"""


class PropertySpec(BaseModel):
    """The expected form of one port property or component parameter.

    ``dimension`` names an entry of :data:`vibecreate.core.model.units.DIMENSIONS` and is
    required when ``kind`` is ``"quantity"``.
    """

    model_config = ConfigDict(frozen=True)

    kind: Literal["quantity", "string", "number", "boolean"]
    dimension: str | None = None
    required: bool = True
    description: str = ""

    @model_validator(mode="after")
    def _check_dimension(self) -> Self:
        if self.kind == "quantity":
            if self.dimension not in DIMENSIONS:
                raise ValueError(f"quantity spec needs a dimension from {sorted(DIMENSIONS)}")
        elif self.dimension is not None:
            raise ValueError("only quantity specs have a dimension")
        return self


class PortTypeSpec(BaseModel):
    """A registered port type: its domain and the properties a port of this type has."""

    model_config = ConfigDict(frozen=True)

    port_type: str
    domain: Domain
    properties: dict[str, PropertySpec] = {}
    description: str = ""


class ComponentKindSpec(BaseModel):
    """A registered component kind and the parameters a component of this kind has."""

    model_config = ConfigDict(frozen=True)

    kind: str
    parameters: dict[str, PropertySpec] = {}
    description: str = ""


class PackRegistry:
    """Component kinds, process kinds, port types and port compatibility rules from packs."""

    def __init__(self) -> None:
        self._component_kinds: dict[str, ComponentKindSpec] = {}
        self._process_kinds: dict[str, str] = {}
        self._port_types: dict[str, PortTypeSpec] = {}
        self._rules: list[CompatibilityRule] = []

    def register_component_kind(
        self,
        kind: str,
        parameters: dict[str, PropertySpec] | None = None,
        description: str = "",
    ) -> None:
        """Register a component kind. Raises ``ValueError`` if it is already registered."""
        _require_new(kind, self._component_kinds, "component kind")
        self._component_kinds[kind] = ComponentKindSpec(
            kind=kind, parameters=parameters or {}, description=description
        )

    def register_process_kind(self, kind: str, description: str = "") -> None:
        """Register a process kind. Raises ``ValueError`` if it is already registered."""
        _require_new(kind, self._process_kinds, "process kind")
        self._process_kinds[kind] = description

    def register_port_type(
        self,
        port_type: str,
        domain: Domain,
        properties: dict[str, PropertySpec] | None = None,
        description: str = "",
    ) -> None:
        """Register a port type. Raises ``ValueError`` if it is already registered."""
        _require_new(port_type, self._port_types, "port type")
        self._port_types[port_type] = PortTypeSpec(
            port_type=port_type, domain=domain, properties=properties or {}, description=description
        )

    def register_compatibility_rule(self, rule: CompatibilityRule) -> None:
        """Register a rule that checks every pair of connected ports."""
        self._rules.append(rule)

    def component_kind(self, kind: str) -> ComponentKindSpec | None:
        """Return the spec of a registered component kind, or None."""
        return self._component_kinds.get(kind)

    def has_process_kind(self, kind: str) -> bool:
        """Return True if ``kind`` is a registered process kind."""
        return kind in self._process_kinds

    def port_type(self, port_type: str) -> PortTypeSpec | None:
        """Return the spec of a registered port type, or None."""
        return self._port_types.get(port_type)

    @property
    def compatibility_rules(self) -> tuple[CompatibilityRule, ...]:
        """All registered compatibility rules, in registration order."""
        return tuple(self._rules)


def _require_new(name: str, existing: Mapping[str, object], what: str) -> None:
    if not name:
        raise ValueError(f"{what} must not be empty")
    if name in existing:
        raise ValueError(f"{what} {name!r} is already registered")
