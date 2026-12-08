import pytest
from pydantic import ValidationError

from vibecreate.core.model.nodes import Port
from vibecreate.core.packs.registry import PackRegistry, PropertySpec
from vibecreate.core.validation.findings import Finding, error, has_errors, warning


def no_findings(a: Port, b: Port) -> list[Finding]:
    return []


def test_registry_ships_empty() -> None:
    registry = PackRegistry()

    assert registry.component_kind("anything") is None
    assert registry.port_type("anything") is None
    assert not registry.has_process_kind("anything")
    assert registry.compatibility_rules == ()


def test_registered_capabilities_can_be_looked_up() -> None:
    registry = PackRegistry()
    spec = PropertySpec(kind="quantity", dimension="length")

    registry.register_component_kind("part", {"size": spec}, "a part")
    registry.register_process_kind("make")
    registry.register_port_type("data.link", "data", {"rate": PropertySpec(kind="number")})
    registry.register_compatibility_rule(no_findings)

    component_kind = registry.component_kind("part")
    assert component_kind is not None
    assert component_kind.parameters == {"size": spec}
    assert registry.has_process_kind("make")
    port_type = registry.port_type("data.link")
    assert port_type is not None
    assert port_type.domain == "data"
    assert registry.compatibility_rules == (no_findings,)


def test_registering_twice_is_an_error() -> None:
    registry = PackRegistry()
    registry.register_component_kind("part")
    registry.register_port_type("data.link", "data")
    registry.register_process_kind("make")

    with pytest.raises(ValueError, match="already registered"):
        registry.register_component_kind("part")
    with pytest.raises(ValueError, match="already registered"):
        registry.register_port_type("data.link", "data")
    with pytest.raises(ValueError, match="already registered"):
        registry.register_process_kind("make")
    with pytest.raises(ValueError, match="must not be empty"):
        registry.register_component_kind("")


def test_property_spec_dimension_rules() -> None:
    with pytest.raises(ValidationError, match="needs a dimension"):
        PropertySpec(kind="quantity")
    with pytest.raises(ValidationError, match="needs a dimension"):
        PropertySpec(kind="quantity", dimension="smell")
    with pytest.raises(ValidationError, match="only quantity"):
        PropertySpec(kind="string", dimension="length")


def test_finding_helpers() -> None:
    findings = [warning("w.code", "careful", "cmp_a"), error("e.code", "broken")]

    assert findings[0].severity == "warning"
    assert findings[0].node_ids == ["cmp_a"]
    assert has_errors(findings)
    assert not has_errors(findings[:1])
