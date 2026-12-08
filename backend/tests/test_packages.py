import importlib

import pytest

PACKAGES = [
    "vibecreate.core",
    "vibecreate.core.model",
    "vibecreate.core.packs",
    "vibecreate.core.validation",
    "vibecreate.core.ai",
    "vibecreate.core.jobs",
    "vibecreate.core.storage",
    "vibecreate.packs",
    "vibecreate.packs.mechanical",
    "vibecreate.packs.fdm",
    "vibecreate.packs.electronics",
    "vibecreate.packs.firmware",
    "vibecreate.packs.app",
    "vibecreate.packs.procurement",
    "vibecreate.packs.guide",
    "vibecreate.packs.safety",
    "vibecreate.catalog",
    "vibecreate.api",
]


@pytest.mark.parametrize("name", PACKAGES)
def test_package_is_importable_and_documented(name: str) -> None:
    module = importlib.import_module(name)

    assert module.__doc__
