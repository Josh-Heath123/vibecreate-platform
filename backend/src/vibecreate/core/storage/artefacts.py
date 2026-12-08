"""A content-addressed artefact store.

Files are stored by the SHA-256 of their content, as ``<sha256>.<extension>``. The same
content is stored once. :class:`ArtefactStore` is the protocol; :class:`LocalArtefactStore`
keeps files in a local folder (``var/artefacts`` by default) and can later be replaced by
an S3-compatible store with the same keys.
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

DEFAULT_ROOT = Path("var/artefacts")

_EXTENSION = re.compile(r"^[a-z0-9]{1,16}$")
_KEY = re.compile(r"^[0-9a-f]{64}\.[a-z0-9]{1,16}$")


@dataclass(frozen=True)
class StoredFile:
    """Where a file was stored: its key (``<sha256>.<ext>``), hash and size."""

    key: str
    sha256: str
    size: int


class ArtefactStore(Protocol):
    """Stores and returns files by content hash."""

    def put(self, data: bytes, extension: str) -> StoredFile:
        """Store ``data`` (idempotent) and return its key."""
        ...

    def get(self, key: str) -> bytes:
        """Return the content stored under ``key``; raise ``KeyError`` if there is none."""
        ...


def key_for(data: bytes, extension: str) -> StoredFile:
    """Return the key ``data`` is stored under with ``extension`` (lowercase, no dot)."""
    if not _EXTENSION.match(extension):
        raise ValueError(f"{extension!r} is not a valid extension")
    digest = hashlib.sha256(data).hexdigest()
    return StoredFile(key=f"{digest}.{extension}", sha256=digest, size=len(data))


class LocalArtefactStore:
    """An :class:`ArtefactStore` in a local folder."""

    def __init__(self, root: Path = DEFAULT_ROOT) -> None:
        self.root = root

    def path(self, key: str) -> Path:
        """Return the local path of ``key`` (whether or not it exists)."""
        if not _KEY.match(key):
            raise KeyError(key)
        return self.root / key

    def put(self, data: bytes, extension: str) -> StoredFile:
        """Store ``data``; writing is atomic, and existing content is not rewritten."""
        stored = key_for(data, extension)
        target = self.path(stored.key)
        if not target.exists():
            self.root.mkdir(parents=True, exist_ok=True)
            fd, temp = tempfile.mkstemp(dir=self.root, prefix=".tmp-")
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            Path(temp).replace(target)
        return stored

    def get(self, key: str) -> bytes:
        """Return the content stored under ``key``."""
        path = self.path(key)
        if not path.is_file():
            raise KeyError(key)
        return path.read_bytes()
