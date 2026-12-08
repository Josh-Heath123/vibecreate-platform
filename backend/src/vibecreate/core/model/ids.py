"""Stable string identifiers: a type prefix, an underscore and a random suffix.

Example: ``cmp_3f9a1c0e7b2d4a65``. Tests and fixtures may pass readable IDs such as
``cmp_base`` as long as the prefix is right.
"""

from __future__ import annotations

import re
import secrets
from typing import Final

PREFIXES: Final[dict[str, str]] = {
    "requirement": "req",
    "function": "fn",
    "subsystem": "sub",
    "component": "cmp",
    "port": "prt",
    "connection": "con",
    "net": "net",
    "constraint": "cst",
    "artefact": "art",
    "process": "prc",
    "instruction": "ins",
    "test": "tst",
    "decision": "dec",
    "issue": "iss",
    "edge": "edg",
    "change_set": "cs",
}
"""ID prefix for each kind of identified object."""

_SUFFIX = re.compile(r"^[a-z0-9][a-z0-9_]*$")


def new_id(kind: str) -> str:
    """Return a new random ID for ``kind`` (a key of :data:`PREFIXES`)."""
    return f"{PREFIXES[kind]}_{secrets.token_hex(8)}"


def has_prefix(identifier: str, kind: str) -> bool:
    """Return True if ``identifier`` is a well-formed ID for ``kind``."""
    prefix = f"{PREFIXES[kind]}_"
    return identifier.startswith(prefix) and bool(_SUFFIX.match(identifier[len(prefix) :]))


def require_prefix(identifier: str, kind: str) -> str:
    """Return ``identifier`` unchanged, or raise ``ValueError`` if it is not a ``kind`` ID."""
    if not has_prefix(identifier, kind):
        raise ValueError(
            f"{identifier!r} is not a valid {kind} ID (expected '{PREFIXES[kind]}_' "
            "followed by lowercase letters, digits or underscores)"
        )
    return identifier
