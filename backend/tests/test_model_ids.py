import pytest

from vibecreate.core.model.ids import PREFIXES, has_prefix, new_id, require_prefix


@pytest.mark.parametrize("kind", PREFIXES)
def test_new_id_has_the_kind_prefix_and_is_valid(kind: str) -> None:
    identifier = new_id(kind)

    assert identifier.startswith(PREFIXES[kind] + "_")
    assert has_prefix(identifier, kind)


def test_new_ids_are_unique() -> None:
    assert len({new_id("component") for _ in range(1000)}) == 1000


def test_readable_ids_are_allowed() -> None:
    assert require_prefix("cmp_base", "component") == "cmp_base"


@pytest.mark.parametrize("bad", ["fn_base", "cmp_", "cmp_Base", "cmpbase", "cmp_base-1"])
def test_malformed_ids_are_rejected(bad: str) -> None:
    assert not has_prefix(bad, "component")
    with pytest.raises(ValueError, match="not a valid component ID"):
        require_prefix(bad, "component")
