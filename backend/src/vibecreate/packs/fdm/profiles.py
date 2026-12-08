"""Printer profiles: user-configured machines, loaded from JSON files, never code.

A profile's ID is its file name without ``.json``. Two generic example profiles ship in
``packs/fdm/printers/``; users add their own files to a folder passed to
:func:`load_profiles`. A later folder overrides an earlier one with the same ID.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from importlib import resources
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from vibecreate.core.model.frozen import FrozenDict
from vibecreate.core.model.units import Length

DEFAULT_PROFILE = "generic_bedslinger_220"
"""The profile used when none is chosen (an example 220 x 220 x 250 mm printer)."""


class BuildVolume(BaseModel):
    """The printable volume along the printer's x, y and z axes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    x: Length
    y: Length
    z: Length


class PrinterProfile(BaseModel):
    """One FDM printer as the user configured it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    build_volume: BuildVolume
    nozzle_diameter: Length
    layer_height: Length
    notes: str | None = None


Profiles = FrozenDict[str, PrinterProfile]


def bundled_profiles_dir() -> Path:
    """The folder of example profiles shipped with the pack."""
    return Path(str(resources.files("vibecreate.packs.fdm").joinpath("printers")))


def load_profiles(*folders: Path, include_bundled: bool = True) -> Profiles:
    """Load every ``*.json`` profile in ``folders`` (after the bundled ones, by default).

    Raises ``ValueError`` naming the file if a profile is invalid.
    """
    search: Iterable[Path] = (bundled_profiles_dir(), *folders) if include_bundled else folders
    profiles: dict[str, PrinterProfile] = {}
    for folder in search:
        for path in sorted(folder.glob("*.json")):
            try:
                profiles[path.stem] = PrinterProfile.model_validate(json.loads(path.read_text()))
            except ValueError as exc:
                raise ValueError(f"invalid printer profile {path}: {exc}") from exc
    return Profiles(profiles)
