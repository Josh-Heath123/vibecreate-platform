"""The pack registry: what capability packs register with the core.

The registry ships empty. A pack gets a :class:`PackRegistrar` with
``registry.for_pack("<name>")`` and registers through it from its ``register`` function
(see docs/pack-interface.md); every registration is stamped with the pack name. The model
validator reads the registry back through the lookup methods of :class:`PackRegistry`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vibecreate.core.model.frozen import FrozenDict
from vibecreate.core.model.nodes import Component, Connection, Domain, Net, Port
from vibecreate.core.model.units import DIMENSIONS
from vibecreate.core.packs.generators import GeneratorSpec, RegisteredGenerator
from vibecreate.core.validation.findings import Finding

if TYPE_CHECKING:
    from vibecreate.core.model.project import ProjectVersion

Propagation = Literal["boundary", "coupled"]
"""How a change crosses a connection or net in the dependency walk (see dependencies.py)."""


class RegistryError(ValueError):
    """A registration is invalid, for example because its name is already registered."""


class PropertySpec(BaseModel):
    """The expected form of one port property or component parameter.

    ``dimension`` names an entry of :data:`vibecreate.core.model.units.DIMENSIONS` and is
    required when ``kind`` is ``"quantity"`` or ``"range"`` (a
    :class:`~vibecreate.core.model.nodes.QuantityRange` whose bounds have that dimension).
    """

    model_config = ConfigDict(frozen=True)

    kind: Literal["quantity", "range", "string", "number", "boolean"]
    dimension: str | None = None
    required: bool = True
    description: str = ""

    @model_validator(mode="after")
    def _check_dimension(self) -> Self:
        if self.kind in ("quantity", "range"):
            if self.dimension not in DIMENSIONS:
                raise ValueError(f"{self.kind} spec needs a dimension from {sorted(DIMENSIONS)}")
        elif self.dimension is not None:
            raise ValueError("only quantity and range specs have a dimension")
        return self


PropertySpecs = FrozenDict[str, PropertySpec]


class ComponentKindSpec(BaseModel):
    """A registered component kind and the parameters a component of this kind has."""

    model_config = ConfigDict(frozen=True)

    kind: str
    pack: str
    parameters: PropertySpecs = PropertySpecs()
    description: str = ""


class ProcessKindSpec(BaseModel):
    """A registered process kind and the parameters a process of this kind has."""

    model_config = ConfigDict(frozen=True)

    kind: str
    pack: str
    parameters: PropertySpecs = PropertySpecs()
    description: str = ""


class PortTypeSpec(BaseModel):
    """A registered port type: its domain and the properties a port of this type has.

    ``max_connections`` limits how many Connections may use one port of this type; net
    membership does not count toward it.
    """

    model_config = ConfigDict(frozen=True)

    port_type: str
    pack: str
    domain: Domain
    properties: PropertySpecs = PropertySpecs()
    max_connections: int | None = Field(default=None, ge=1)
    description: str = ""


class _LinkTypeSpec(BaseModel):
    """What connection types and net types share: how changes propagate across them."""

    model_config = ConfigDict(frozen=True)

    pack: str
    propagation: Propagation = "boundary"
    coupled_properties: frozenset[str] = frozenset()
    """Port property names a change crosses on. Only for ``coupled`` propagation."""
    description: str = ""

    @model_validator(mode="after")
    def _check_propagation(self) -> Self:
        if (self.propagation == "coupled") != bool(self.coupled_properties):
            raise ValueError("coupled propagation needs coupled_properties, and only it has them")
        return self


class ConnectionTypeSpec(_LinkTypeSpec):
    """A registered connection type: which domains it may join and how changes cross it."""

    connection_type: str
    domains: frozenset[Domain] = Field(min_length=1)


class NetRoleSpec(BaseModel):
    """A role a member port can play on a net of one type (ADR-0009).

    ``port_types``, when set, limits the role to those port types (a subset of the net
    type's ``member_port_types``). A net must have ``min_members`` to ``max_members``
    (None: no limit) members with this role. Both rules are checked when the net type
    is registered.
    """

    model_config = ConfigDict(frozen=True)

    port_types: frozenset[str] | None = None
    min_members: int = Field(default=0, ge=0)
    max_members: int | None = Field(default=None, ge=0)
    description: str = ""


class NetTypeSpec(_LinkTypeSpec):
    """A registered net type: member port types, member roles, propagation, validator.

    With ``roles``, every member must play one of them; without, no member may have one.
    """

    net_type: str
    member_port_types: frozenset[str] = Field(min_length=1)
    roles: FrozenDict[str, NetRoleSpec] = FrozenDict()
    validator: NetValidator | None = None

    @model_validator(mode="after")
    def _check_roles(self) -> Self:
        for name, role in self.roles.items():
            if not name:
                raise ValueError("a role name must not be empty")
            outside = sorted((role.port_types or frozenset()) - self.member_port_types)
            if outside:
                raise ValueError(
                    f"role {name!r} allows port types {outside}, which are not member port types"
                )
            if role.max_members is not None and role.min_members > role.max_members:
                raise ValueError(
                    f"role {name!r}: min_members {role.min_members} is greater than "
                    f"max_members {role.max_members}"
                )
        return self


@dataclass(frozen=True)
class ConnectionContext:
    """What a compatibility rule sees. ``port_a`` has the rule's first port type."""

    version: ProjectVersion
    connection: Connection
    connection_type: ConnectionTypeSpec
    port_a: Port
    port_b: Port
    component_a: Component
    component_b: Component
    spec_a: PortTypeSpec
    spec_b: PortTypeSpec


@dataclass(frozen=True)
class NetPort:
    """One member of a net as a validator sees it: the port, the component that owns it,
    its port type and its role on the net (None on a net type without roles)."""

    port: Port
    component: Component
    spec: PortTypeSpec
    role: str | None = None


@dataclass(frozen=True)
class NetContext:
    """What a net validator sees: the net, its type and its members in member order.

    The validator runs only when every member passed the core checks, roles included,
    so each member's role is one the net type declares.
    """

    version: ProjectVersion
    net: Net
    net_type: NetTypeSpec
    members: tuple[NetPort, ...]

    def members_with_role(self, role: str) -> tuple[NetPort, ...]:
        """The members that play ``role``, in member order."""
        return tuple(m for m in self.members if m.role == role)

    def role_of(self, port_id: str) -> str | None:
        """The role of member port ``port_id``, or None."""
        return next((m.role for m in self.members if m.port.id == port_id), None)


@dataclass(frozen=True)
class ValidatorContext:
    """What a model-level validator sees besides the version.

    ``invalid_ports`` are the IDs of ports that failed their own checks (unregistered
    type, missing or mistyped property); validators should skip them.
    """

    port_types: FrozenDict[str, PortTypeSpec]
    port_owners: FrozenDict[str, Component]
    invalid_ports: frozenset[str]


CompatibilityRule = Callable[[ConnectionContext], Iterable[Finding]]
"""Checks one connection between two port types and returns findings (empty if fine)."""

NetValidator = Callable[[NetContext], Iterable[Finding]]
"""Checks one net over all its members."""

ModelValidator = Callable[["ProjectVersion", ValidatorContext], Iterable[Finding]]
"""Checks a whole version."""

NetTypeSpec.model_rebuild()


@dataclass(frozen=True)
class RegisteredRule:
    """A compatibility rule with the pack that registered it and the pair it is for."""

    pack: str
    name: str
    port_type_a: str
    port_type_b: str
    rule: CompatibilityRule


@dataclass(frozen=True)
class RegisteredValidator:
    """A model-level validator with the pack that registered it."""

    pack: str
    name: str
    fn: ModelValidator


class PackRegistry:
    """Everything packs register: kinds, port, connection and net types, rules, validators.

    With ``strict=True`` (all tests) an exception raised by a pack rule or validator
    propagates; otherwise validation turns it into a ``pack.rule_failed`` finding.
    """

    def __init__(self, *, strict: bool = False) -> None:
        self.strict = strict
        self._component_kinds: dict[str, ComponentKindSpec] = {}
        self._process_kinds: dict[str, ProcessKindSpec] = {}
        self._port_types: dict[str, PortTypeSpec] = {}
        self._connection_types: dict[str, ConnectionTypeSpec] = {}
        self._net_types: dict[str, NetTypeSpec] = {}
        self._rules: dict[frozenset[str], list[RegisteredRule]] = {}
        self._validators: dict[str, RegisteredValidator] = {}
        self._generators: dict[str, RegisteredGenerator] = {}

    def for_pack(self, pack: str) -> PackRegistrar:
        """Return a registrar that stamps every registration with ``pack``."""
        if not pack:
            raise RegistryError("pack name must not be empty")
        return PackRegistrar(self, pack)

    def component_kind(self, kind: str) -> ComponentKindSpec | None:
        """Return the spec of a registered component kind, or None."""
        return self._component_kinds.get(kind)

    def process_kind(self, kind: str) -> ProcessKindSpec | None:
        """Return the spec of a registered process kind, or None."""
        return self._process_kinds.get(kind)

    def port_type(self, port_type: str) -> PortTypeSpec | None:
        """Return the spec of a registered port type, or None."""
        return self._port_types.get(port_type)

    def port_types(self) -> FrozenDict[str, PortTypeSpec]:
        """Return every registered port type, keyed by name."""
        return FrozenDict(self._port_types)

    def connection_type(self, connection_type: str) -> ConnectionTypeSpec | None:
        """Return the spec of a registered connection type, or None."""
        return self._connection_types.get(connection_type)

    def net_type(self, net_type: str) -> NetTypeSpec | None:
        """Return the spec of a registered net type, or None."""
        return self._net_types.get(net_type)

    def rules_for(self, port_type_a: str, port_type_b: str) -> tuple[RegisteredRule, ...]:
        """Return the rules registered for this unordered pair of port types."""
        return tuple(self._rules.get(frozenset((port_type_a, port_type_b)), ()))

    @property
    def validators(self) -> tuple[RegisteredValidator, ...]:
        """All model-level validators, in registration order."""
        return tuple(self._validators.values())

    def generator(self, name: str) -> RegisteredGenerator | None:
        """Return a registered generator, or None."""
        return self._generators.get(name)


class PackRegistrar:
    """Registers one pack's capabilities. Obtain it with :meth:`PackRegistry.for_pack`.

    Every method raises :class:`RegistryError` if the name is empty or already registered.
    """

    def __init__(self, registry: PackRegistry, pack: str) -> None:
        self._registry = registry
        self.pack = pack

    def component_kind(
        self,
        name: str,
        properties: Mapping[str, PropertySpec] | None = None,
        description: str = "",
    ) -> None:
        """Register a component kind and the parameters its components have."""
        _require_new(name, self._registry._component_kinds, "component kind")
        self._registry._component_kinds[name] = ComponentKindSpec(
            kind=name, pack=self.pack, parameters=PropertySpecs(properties), description=description
        )

    def process_kind(
        self,
        name: str,
        properties: Mapping[str, PropertySpec] | None = None,
        description: str = "",
    ) -> None:
        """Register a process kind and the parameters its processes have.

        The parameters are checked like a component kind's, with ``process.*`` codes.
        """
        _require_new(name, self._registry._process_kinds, "process kind")
        self._registry._process_kinds[name] = ProcessKindSpec(
            kind=name, pack=self.pack, parameters=PropertySpecs(properties), description=description
        )

    def port_type(
        self,
        name: str,
        domain: Domain,
        properties: Mapping[str, PropertySpec] | None = None,
        max_connections: int | None = None,
        description: str = "",
    ) -> None:
        """Register a port type. The domain lives here, not on ports."""
        _require_new(name, self._registry._port_types, "port type")
        self._registry._port_types[name] = _build(
            PortTypeSpec,
            port_type=name,
            pack=self.pack,
            domain=domain,
            properties=PropertySpecs(properties),
            max_connections=max_connections,
            description=description,
        )

    def connection_type(
        self,
        name: str,
        domains: Iterable[Domain],
        propagation: Propagation = "boundary",
        coupled_properties: Iterable[str] = (),
        description: str = "",
    ) -> None:
        """Register a connection type: the domains it may join and how changes cross it."""
        _require_new(name, self._registry._connection_types, "connection type")
        self._registry._connection_types[name] = _build(
            ConnectionTypeSpec,
            connection_type=name,
            pack=self.pack,
            domains=frozenset(domains),
            propagation=propagation,
            coupled_properties=frozenset(coupled_properties),
            description=description,
        )

    def net_type(
        self,
        name: str,
        member_port_types: Iterable[str],
        propagation: Propagation = "boundary",
        coupled_properties: Iterable[str] = (),
        validator: NetValidator | None = None,
        description: str = "",
        roles: Mapping[str, NetRoleSpec] | None = None,
    ) -> None:
        """Register a net type: its member port types, member roles and validator.

        Raises :class:`RegistryError` if a role's ``port_types`` are not member port
        types, or its ``min_members`` is greater than its ``max_members``.
        """
        _require_new(name, self._registry._net_types, "net type")
        self._registry._net_types[name] = _build(
            NetTypeSpec,
            net_type=name,
            pack=self.pack,
            member_port_types=frozenset(member_port_types),
            propagation=propagation,
            coupled_properties=frozenset(coupled_properties),
            roles=FrozenDict(roles or {}),
            validator=validator,
            description=description,
        )

    def compatibility_rule(
        self, port_type_a: str, port_type_b: str, rule: CompatibilityRule
    ) -> None:
        """Register a rule for connections between this unordered pair of port types.

        The rule's name is its ``__name__``. In the context it receives, ``port_a`` has
        ``port_type_a`` (for a pair of equal types, the connection's order is kept).
        """
        name = getattr(rule, "__name__", repr(rule))
        rules = self._registry._rules.setdefault(frozenset((port_type_a, port_type_b)), [])
        if any(r.name == name for r in rules):
            raise RegistryError(
                f"compatibility rule {name!r} for ({port_type_a}, {port_type_b}) is already "
                "registered"
            )
        rules.append(RegisteredRule(self.pack, name, port_type_a, port_type_b, rule))

    def validator(self, name: str, fn: ModelValidator) -> None:
        """Register a whole-model validator: ``fn(version, ctx) -> findings``."""
        _require_new(name, self._registry._validators, "validator")
        self._registry._validators[name] = RegisteredValidator(self.pack, name, fn)

    def generator(self, name: str, spec: GeneratorSpec[Any]) -> None:
        """Register a generator (see :mod:`vibecreate.core.packs.generators`)."""
        _require_new(name, self._registry._generators, "generator")
        self._registry._generators[name] = RegisteredGenerator(self.pack, name, spec)


def _require_new(name: str, existing: Mapping[str, object], what: str) -> None:
    if not name:
        raise RegistryError(f"{what} name must not be empty")
    if name in existing:
        raise RegistryError(f"{what} {name!r} is already registered")


def _build[S: BaseModel](spec_class: type[S], **fields: object) -> S:
    """Build a spec, turning a validation error into a :class:`RegistryError`."""
    try:
        return spec_class.model_validate(fields)
    except ValueError as exc:
        raise RegistryError(str(exc)) from exc
