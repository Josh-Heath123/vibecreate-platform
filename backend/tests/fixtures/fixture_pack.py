"""A test-only pack: what R1-R3 need that no real pack provides yet.

It registers through the same ``PackRegistrar`` API a real pack under ``packs/`` uses.
The real ``mechanical``, ``fdm`` and ``electronics`` packs provide the enclosure kinds,
the print process and the electrical kinds and types with their rules;
:func:`register_all` registers them all with this one.
"""

from __future__ import annotations

from vibecreate.core.model.nodes import Domain
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.registry import (
    ConnectionContext,
    PackRegistrar,
    PackRegistry,
    PropertySpec,
    ValidatorContext,
)
from vibecreate.core.validation.findings import Finding, error
from vibecreate.packs import electronics, fdm, mechanical

PACK = "fixture"

LENGTH = PropertySpec(kind="quantity", dimension="length")
ANGLE = PropertySpec(kind="quantity", dimension="angle", required=False)
TORQUE = PropertySpec(kind="quantity", dimension="torque")
TIME = PropertySpec(kind="quantity", dimension="time", required=False)
NUMBER = PropertySpec(kind="number")
STRING = PropertySpec(kind="string")

COMPONENT_KINDS: dict[str, dict[str, PropertySpec]] = {
    "purchased_part.display": {},
    "purchased_part.button": {},
    "purchased_part.servo": {"stall_torque": TORQUE, "rest_angle": ANGLE},
    "purchased_part.sensor": {},
    "purchased_part.rtc": {},
    "purchased_part.sd_card": {},
    "purchased_part.motor": {},
    "purchased_part.pulley": {},
    "purchased_part.belt": {},
    "carriage": {},
    "firmware_module": {"log_interval": TIME},
    "web_app": {},
}

PORT_TYPES: dict[str, dict[str, PropertySpec]] = {
    # Mechanical (the enclosure port types are in packs/mechanical)
    "mechanical.servo_spline": {"teeth": NUMBER},
    "mechanical.horn_mount": {"teeth": NUMBER},
    "mechanical.servo_body": {"size": STRING},
    "mechanical.servo_pocket": {"size": STRING},
    "mechanical.shaft": {"bore": LENGTH},
    "mechanical.bore": {"bore": LENGTH},
    "mechanical.belt_drive": {"pitch": LENGTH},
    "mechanical.belt": {"pitch": LENGTH},
    # Data
    "data.http_server": {},
    "data.http_client": {},
}

COUPLED_CONNECTION_TYPES: dict[str, tuple[Domain, str]] = {
    "mechanical.shaft_fit": ("mechanical", "bore"),
    "mechanical.belt_mesh": ("mechanical", "pitch"),
}

BOUNDARY_CONNECTION_TYPES: dict[str, Domain] = {
    "mechanical.spline": "mechanical",
    "mechanical.pocket_fit": "mechanical",
    "data.http": "data",
}

COMPATIBLE_PAIRS: frozenset[frozenset[str]] = frozenset(
    frozenset(pair)
    for pair in (
        ("mechanical.clearance_hole", "mechanical.threaded_male"),
        ("mechanical.threaded_male", "mechanical.threaded_female"),
        ("mechanical.insert_body", "mechanical.insert_boss"),
        ("mechanical.panel_mount", "mechanical.panel_cutout"),
        ("mechanical.lid_joint",),
        ("mechanical.servo_spline", "mechanical.horn_mount"),
        ("mechanical.servo_body", "mechanical.servo_pocket"),
        ("mechanical.shaft", "mechanical.bore"),
        ("mechanical.belt_drive", "mechanical.belt"),
        ("electrical.pwm_output", "electrical.pwm_input"),
        ("electrical.gpio", "electrical.pwm_input"),
        ("electrical.gpio", "electrical.digital_input"),
        ("electrical.power_output", "electrical.power_input"),
        ("electrical.ground",),
        ("electrical.spi_controller", "electrical.spi_target"),
        ("data.http_server", "data.http_client"),
    )
)


def register_all(registry: PackRegistry, profiles: fdm.Profiles | None = None) -> None:
    """Register the real packs R1-R3 use and this fixture pack: everything they need."""
    mechanical.register(registry.for_pack(mechanical.PACK))
    fdm.register(registry.for_pack(fdm.PACK), profiles)
    electronics.register(registry.for_pack(electronics.PACK))
    register(registry)


def register(registry: PackRegistry) -> None:
    """Register what no real pack provides yet, as a real pack's ``register`` would."""
    pack = registry.for_pack(PACK)
    for kind, parameters in COMPONENT_KINDS.items():
        pack.component_kind(kind, parameters)
    for port_type, properties in PORT_TYPES.items():
        domain = _domain(port_type)
        pack.port_type(port_type, domain, properties)
    for name, (domain, coupled_on) in COUPLED_CONNECTION_TYPES.items():
        pack.connection_type(name, [domain], "coupled", [coupled_on])
    for name, domain in BOUNDARY_CONNECTION_TYPES.items():
        pack.connection_type(name, [domain])
    _register_rules(pack)
    pack.validator("port_pairs", port_type_pairs)


def _register_rules(pack: PackRegistrar) -> None:
    pack.compatibility_rule("mechanical.servo_spline", "mechanical.horn_mount", same_teeth)
    pack.compatibility_rule("mechanical.servo_body", "mechanical.servo_pocket", same_size)


def _domain(port_type: str) -> Domain:
    prefix = port_type.split(".")[0]
    domains: dict[str, Domain] = {
        "mechanical": "mechanical",
        "data": "data",
    }
    return domains[prefix]


# --- Model-level validator -------------------------------------------------------------


def port_type_pairs(version: ProjectVersion, ctx: ValidatorContext) -> list[Finding]:
    """Only listed port-type pairs may connect (rejects, e.g., PWM output to power input)."""
    findings: list[Finding] = []
    ports = version.ports_by_id()
    for connection in version.connections():
        a, b = ports.get(connection.port_a), ports.get(connection.port_b)
        if a is None or b is None or {a.id, b.id} & ctx.invalid_ports:
            continue
        if ctx.port_types[a.port_type].domain != ctx.port_types[b.port_type].domain:
            continue  # core reports connection.domain_mismatch
        if frozenset((a.port_type, b.port_type)) not in COMPATIBLE_PAIRS:
            owners = ctx.port_owners
            findings.append(
                error(
                    "fixture.incompatible_port_types",
                    f"{a.port_type} cannot connect to {b.port_type}",
                    connection.id,
                    owners[a.id].id,
                    owners[b.id].id,
                    port_ids=(a.id, b.id),
                )
            )
    return findings


# --- Compatibility rules (port_a has the first registered port type) -------------------


def _same(ctx: ConnectionContext, name: str) -> list[Finding]:
    x, y = (p.properties.get(name) for p in (ctx.port_a, ctx.port_b))
    if x is not None and y is not None and x.value != y.value:
        return [error("fixture.mismatch", f"{name} {x.value!r} does not match {y.value!r}")]
    return []


def same_teeth(ctx: ConnectionContext) -> list[Finding]:
    """Servo splines and horn mounts need equal teeth."""
    return _same(ctx, "teeth")


def same_size(ctx: ConnectionContext) -> list[Finding]:
    """Servo bodies and pockets need the same size."""
    return _same(ctx, "size")
