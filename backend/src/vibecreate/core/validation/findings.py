"""Findings: the one result type every validator returns."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel, ConfigDict

Severity = Literal["error", "warning", "info"]

FindingKey = tuple[str, tuple[str, ...], tuple[str, ...]]
"""The identity of a finding: code, sorted node IDs and sorted port IDs."""


class Finding(BaseModel):
    """A problem or note about model state.

    ``code`` is a stable dotted identifier (for example ``edge.dangling``) that tests and
    the front end can match on; ``message`` is for people. ``port_ids`` names the ports a
    port-level finding is about (ports are not nodes; their owners are in ``node_ids``).
    """

    model_config = ConfigDict(frozen=True)

    severity: Severity
    code: str
    message: str
    node_ids: tuple[str, ...] = ()
    port_ids: tuple[str, ...] = ()

    @property
    def key(self) -> FindingKey:
        """This finding's identity, used to tell new findings from pre-existing ones."""
        return (self.code, tuple(sorted(self.node_ids)), tuple(sorted(self.port_ids)))


def error(code: str, message: str, *node_ids: str, port_ids: Iterable[str] = ()) -> Finding:
    """Return an error finding."""
    return Finding(
        severity="error", code=code, message=message, node_ids=node_ids, port_ids=tuple(port_ids)
    )


def warning(code: str, message: str, *node_ids: str, port_ids: Iterable[str] = ()) -> Finding:
    """Return a warning finding."""
    return Finding(
        severity="warning", code=code, message=message, node_ids=node_ids, port_ids=tuple(port_ids)
    )


def info(code: str, message: str, *node_ids: str, port_ids: Iterable[str] = ()) -> Finding:
    """Return an info finding."""
    return Finding(
        severity="info", code=code, message=message, node_ids=node_ids, port_ids=tuple(port_ids)
    )


def has_errors(findings: Iterable[Finding]) -> bool:
    """Return True if any finding is an error."""
    return any(f.severity == "error" for f in findings)
