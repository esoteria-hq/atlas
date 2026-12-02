"""Chrome loads the extensions the machine's setup fetched (browser-use's defaults and the password
managers) as it starts, under their own IDs, and none where there are none, as on a developer's
Mac. Google Chrome ignores --load-extension, so they are loaded over its remote-control socket."""

import asyncio
import json
from pathlib import Path

import pytest

from cloud_computer import chrome
from cloud_computer.chrome import Chrome, extension_folders

EXTENSIONS = Path(__file__).parent / "extensions"
KEEPER_ID = "nokcdbifnhmkmjmhjccpbdllnlgckfmd"


def test_each_unpacked_extension_is_found(tmp_path: Path) -> None:
    for name in ("ublock-origin-lite", "bitwarden"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "manifest.json").write_text(json.dumps({"manifest_version": 3}))
    (tmp_path / ".half-fetched").mkdir()  # an unfinished fetch has no manifest yet

    assert extension_folders(tmp_path) == [tmp_path / "bitwarden", tmp_path / "ublock-origin-lite"]
    assert extension_folders(tmp_path / "missing") == []


def test_chrome_starts_with_each_extension_loaded_under_its_own_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chrome, "EXTENSIONS", EXTENSIONS)

    async def started() -> set[str]:
        browser = Chrome(tmp_path / "profile", headless=True)
        await browser.start()
        try:
            return browser.extensions
        finally:
            await browser.close()

    # The manifest's key names it, wherever its folder is.
    assert asyncio.run(started()) == {KEEPER_ID}


def test_no_extensions_none_loaded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chrome, "EXTENSIONS", tmp_path / "missing")

    async def started() -> set[str]:
        browser = Chrome(tmp_path / "profile", headless=True)
        await browser.start()
        try:
            return browser.extensions
        finally:
            await browser.close()

    assert asyncio.run(started()) == set()
