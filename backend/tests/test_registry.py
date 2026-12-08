from collections.abc import Callable

import pytest

from vibecreate.core.jobs.runner import JobSpec
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.generators import GeneratorInputs, GeneratorSpec
from vibecreate.core.packs.registry import (
    ConnectionContext,
    NetContext,
    PackRegistry,
    PropertySpec,
    RegistryError,
    ValidatorContext,
)
from vibecreate.core.validation.findings import Finding, error, has_errors, info, warning


def no_findings(ctx: ConnectionContext) -> list[Finding]:
    return []


def no_net_findings(ctx: NetContext) -> list[Finding]:
    return []


def no_model_findings(version: ProjectVersion, ctx: ValidatorContext) -> list[Finding]:
    return []


NO_FILES: GeneratorSpec[None] = GeneratorSpec(
    read=lambda version, target: GeneratorInputs(values=None, read=frozenset({target})),
    job=lambda inputs: JobSpec(image="none", command=("true",)),
    artefacts=lambda inputs, result: [],
)


def test_registry_ships_empty() -> None:
    registry = PackRegistry()

    assert registry.component_kind("anything") is None
    assert registry.process_kind("anything") is None
    assert registry.port_type("anything") is None
    assert registry.connection_type("anything") is None
    assert registry.net_type("anything") is None
    assert registry.rules_for("a", "b") == ()
    assert registry.validators == ()
    assert registry.generator("anything") is None
    assert registry.port_types() == {}
    assert not registry.strict


def test_registrations_are_stamped_with_the_pack_and_can_be_looked_up() -> None:
    registry = PackRegistry()
    pack = registry.for_pack("demo")
    spec = PropertySpec(kind="quantity", dimension="length")

    pack.component_kind("part", {"size": spec}, "a part")
    pack.process_kind("make")
    pack.port_type("data.link", "data", {"rate": PropertySpec(kind="number")}, max_connections=2)
    pack.connection_type("fit", ["mechanical"], "coupled", ["size"])
    pack.net_type("bus", ["data.link"], validator=no_net_findings)
    pack.compatibility_rule("data.link", "data.other", no_findings)
    pack.validator("nothing", no_model_findings)

    component_kind = registry.component_kind("part")
    assert component_kind is not None
    assert component_kind.parameters == {"size": spec}
    assert component_kind.pack == "demo"
    assert registry.process_kind("make") is not None
    port_type = registry.port_type("data.link")
    assert port_type is not None
    assert (port_type.domain, port_type.max_connections, port_type.pack) == ("data", 2, "demo")
    connection_type = registry.connection_type("fit")
    assert connection_type is not None
    assert connection_type.domains == {"mechanical"}
    assert connection_type.coupled_properties == {"size"}
    net_type = registry.net_type("bus")
    assert net_type is not None
    assert net_type.propagation == "boundary"
    assert net_type.validator is no_net_findings
    # Rules are keyed by the unordered pair.
    (rule,) = registry.rules_for("data.other", "data.link")
    assert (rule.pack, rule.name, rule.port_type_a) == ("demo", "no_findings", "data.link")
    assert [(v.pack, v.name) for v in registry.validators] == [("demo", "nothing")]


@pytest.mark.parametrize(
    "register",
    [
        lambda r: r.for_pack("b").component_kind("part"),
        lambda r: r.for_pack("b").process_kind("make"),
        lambda r: r.for_pack("b").port_type("data.link", "data"),
        lambda r: r.for_pack("b").connection_type("fit", ["mechanical"]),
        lambda r: r.for_pack("b").net_type("bus", ["data.link"]),
        lambda r: r.for_pack("b").compatibility_rule("data.y", "data.x", no_findings),
        lambda r: r.for_pack("b").validator("check", no_model_findings),
        lambda r: r.for_pack("b").generator("make_files", NO_FILES),
    ],
)
def test_registering_a_name_twice_is_an_error(register: Callable[[PackRegistry], None]) -> None:
    registry = PackRegistry()
    pack = registry.for_pack("a")
    pack.component_kind("part")
    pack.process_kind("make")
    pack.port_type("data.link", "data")
    pack.connection_type("fit", ["mechanical"])
    pack.net_type("bus", ["data.link"])
    pack.compatibility_rule("data.x", "data.y", no_findings)
    pack.validator("check", no_model_findings)
    pack.generator("make_files", NO_FILES)

    with pytest.raises(RegistryError, match="already registered"):
        register(registry)


def test_invalid_registrations_raise_registry_error() -> None:
    pack = PackRegistry().for_pack("a")

    with pytest.raises(RegistryError, match="must not be empty"):
        pack.component_kind("")
    with pytest.raises(RegistryError, match="must not be empty"):
        PackRegistry().for_pack("")
    with pytest.raises(RegistryError, match="coupled propagation needs coupled_properties"):
        pack.connection_type("fit", ["mechanical"], "coupled")
    with pytest.raises(RegistryError, match="coupled propagation needs coupled_properties"):
        pack.net_type("bus", ["data.link"], "boundary", ["size"])
    with pytest.raises(RegistryError, match="at least 1"):
        pack.connection_type("nothing", [])
    with pytest.raises(RegistryError, match="greater than or equal to 1"):
        pack.port_type("data.link", "data", max_connections=0)
    assert issubclass(RegistryError, ValueError)


def test_property_spec_dimension_rules() -> None:
    with pytest.raises(ValueError, match="needs a dimension"):
        PropertySpec(kind="quantity")
    with pytest.raises(ValueError, match="needs a dimension"):
        PropertySpec(kind="quantity", dimension="smell")
    with pytest.raises(ValueError, match="only quantity"):
        PropertySpec(kind="string", dimension="length")


def test_finding_helpers_and_identity() -> None:
    findings = [
        warning("w.code", "careful", "cmp_a"),
        error("e.code", "broken", "cmp_b", "cmp_a", port_ids=["prt_z", "prt_y"]),
        info("i.code", "note"),
    ]

    assert findings[0].severity == "warning"
    assert findings[0].node_ids == ("cmp_a",)
    assert findings[2].severity == "info"
    assert has_errors(findings)
    assert not has_errors(findings[:1])
    assert findings[1].key == ("e.code", ("cmp_a", "cmp_b"), ("prt_y", "prt_z"), None)
    with_rule = error("e.code", "broken", "cmp_b", "cmp_a", port_ids=["prt_z", "prt_y"], rule="p:r")
    assert with_rule.key == ("e.code", ("cmp_a", "cmp_b"), ("prt_y", "prt_z"), "p:r")
    assert with_rule.key[:3] == findings[1].key[:3]
