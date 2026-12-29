"""Windows compatibility for cloud_computer's downloads, uploads, worker environment and CLI."""

import os
from pathlib import Path

import pytest

from cloud_computer import (
    files,
)
from cloud_computer.files import Files, NoSuchFile


def test_files_artifact_works_without_dir_fd_and_refuses_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    nested = downloads / "sub"
    nested.mkdir()
    target = nested / "notes.txt"
    target.write_bytes(b"atlas-data")
    outside = tmp_path / "secret.txt"
    outside.write_bytes(b"secret")
    link = downloads / "escape.txt"
    link.symlink_to(outside)

    monkeypatch.setattr(files, "OPENS_FOLDERS", False)
    monkeypatch.delattr(os, "O_DIRECTORY", raising=False)
    monkeypatch.delattr(os, "O_NONBLOCK", raising=False)

    store = Files(downloads, work=None)
    artifact = store.artifact("downloads/sub/notes.txt")
    assert artifact.name == "notes.txt"
    assert artifact.content == b"atlas-data"

    with pytest.raises(NoSuchFile):
        store.artifact("downloads/escape.txt")
