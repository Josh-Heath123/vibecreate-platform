"""Shared pytest fixtures: a strict registry loaded with the fixture pack, and R1-R3."""

from __future__ import annotations

import pytest

from fixtures import fixture_pack
from fixtures.r1_enclosure import build_r1
from fixtures.r2_data_logger import build_r2
from fixtures.r3_pan_tilt import build_r3
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.registry import PackRegistry


@pytest.fixture
def registry() -> PackRegistry:
    """A strict registry (pack exceptions propagate) with the real packs R1-R3 use and
    the fixture pack registered."""
    registry = PackRegistry(strict=True)
    fixture_pack.register_all(registry)
    return registry


@pytest.fixture
def r1(registry: PackRegistry) -> ProjectVersion:
    """The final version of R1."""
    return build_r1(registry)


@pytest.fixture
def r2(registry: PackRegistry) -> ProjectVersion:
    """The final version of R2."""
    return build_r2(registry)


@pytest.fixture
def r3(registry: PackRegistry) -> ProjectVersion:
    """The final version of R3."""
    return build_r3(registry)
