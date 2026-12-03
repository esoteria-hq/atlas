"""A reading of folders newly open names each folder and where it is, the documents mounted for
a Self-hosted Atlas among them."""

from pathlib import Path

import pytest

from atlas.api import rolodex_folders


def test_a_reading_of_a_newly_open_folder_names_it_and_where_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_HOME", "/data/atlas")
    monkeypatch.setenv("ATLAS_DOCUMENTS", "/documents")

    words = rolodex_folders.words(["documents", "mounted"], "2023-12-03")

    assert "Documents (~/Documents), Mounted documents (/documents) opened" in words
