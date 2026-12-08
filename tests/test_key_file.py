"""The profile's key file writes cleanly on Windows too, where os.fchmod does not exist."""

import os
from pathlib import Path

import pytest

from atlas import key_file, paths


def test_replace_succeeds_without_os_fchmod_and_keeps_utf8_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(paths, "key_file", lambda: tmp_path / "keys.env")
    monkeypatch.delattr(os, "fchmod", raising=False)
    (tmp_path / "keys.env").write_text("KEEP=café\nOLD=before\n", encoding="utf-8")

    key_file.replace({"OLD", "NEW"}, {"NEW": "naïve"})

    assert key_file.values({"KEEP", "OLD", "NEW"}) == {"KEEP": "café", "NEW": "naïve"}
    assert (tmp_path / "keys.env").read_text(encoding="utf-8") == "KEEP=café\nNEW=naïve\n"
