"""Shared pytest fixtures: a registry loaded with the fixture pack, and R1 and R3."""

from __future__ import annotations

import pytest

from fixtures import fixture_pack
from fixtures.r1_enclosure import build_r1
from fixtures.r3_pan_tilt import build_r3
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.registry import PackRegistry


@pytest.fixture
def registry() -> PackRegistry:
    """A registry with the fixture pack registered."""
    registry = PackRegistry()
    fixture_pack.register(registry)
    return registry


@pytest.fixture
def r1(registry: PackRegistry) -> ProjectVersion:
    """The final version of R1."""
    return build_r1(registry)


@pytest.fixture
def r3(registry: PackRegistry) -> ProjectVersion:
    """The final version of R3."""
    return build_r3(registry)
