import hashlib
from pathlib import Path

import pytest

from vibecreate.core.storage import LocalArtefactStore


def test_files_are_stored_by_content_hash(tmp_path: Path) -> None:
    store = LocalArtefactStore(tmp_path / "artefacts")

    stored = store.put(b"solid", "stl")

    digest = hashlib.sha256(b"solid").hexdigest()
    assert stored.sha256 == digest
    assert stored.key == f"{digest}.stl"
    assert stored.size == 5
    assert store.path(stored.key) == tmp_path / "artefacts" / f"{digest}.stl"
    assert store.get(stored.key) == b"solid"


def test_storing_the_same_content_twice_keeps_one_file(tmp_path: Path) -> None:
    store = LocalArtefactStore(tmp_path)

    first, second = store.put(b"same", "step"), store.put(b"same", "step")

    assert first == second
    assert [p.name for p in tmp_path.iterdir()] == [first.key]


def test_unknown_and_malformed_keys_are_key_errors(tmp_path: Path) -> None:
    store = LocalArtefactStore(tmp_path)

    with pytest.raises(KeyError):
        store.get("0" * 64 + ".stl")
    with pytest.raises(KeyError):
        store.get("../../etc/passwd")


@pytest.mark.parametrize("extension", ["", ".stl", "STL", "a/b", "x" * 17])
def test_extensions_are_checked(tmp_path: Path, extension: str) -> None:
    with pytest.raises(ValueError, match="not a valid extension"):
        LocalArtefactStore(tmp_path).put(b"x", extension)
