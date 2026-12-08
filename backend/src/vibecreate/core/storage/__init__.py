"""Artefact store (content-addressed files) and, later, per-project Git repositories."""

from vibecreate.core.storage.artefacts import ArtefactStore, LocalArtefactStore, StoredFile

__all__ = ["ArtefactStore", "LocalArtefactStore", "StoredFile"]
