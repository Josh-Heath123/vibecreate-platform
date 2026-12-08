"""Findings: the one result type every validator returns."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel, ConfigDict

Severity = Literal["error", "warning", "info"]


class Finding(BaseModel):
    """A problem or note about model state.

    ``code`` is a stable dotted identifier (for example ``edge.dangling``) that tests and
    the front end can match on; ``message`` is for people.
    """

    model_config = ConfigDict(frozen=True)

    severity: Severity
    code: str
    message: str
    node_ids: list[str] = []


def error(code: str, message: str, *node_ids: str) -> Finding:
    """Return an error finding."""
    return Finding(severity="error", code=code, message=message, node_ids=list(node_ids))


def warning(code: str, message: str, *node_ids: str) -> Finding:
    """Return a warning finding."""
    return Finding(severity="warning", code=code, message=message, node_ids=list(node_ids))


def has_errors(findings: Iterable[Finding]) -> bool:
    """Return True if any finding is an error."""
    return any(f.severity == "error" for f in findings)
