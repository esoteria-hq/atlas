"""Each task's Chrome profile lives on the cloud computer's data disk, so its caches are bounded
and dropped whenever no Chrome has the profile open: as a Chrome starts on it, and for every
task as the service starts. Sign-ins and other profile data stay. Seen 2026-10-21: after many
tasks a machine's data disk reached its reserve and it refused every file and command."""

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.chrome import Chrome
from cloud_computer.keys import hash_of


def cached_profile(profile: Path) -> None:
    """A profile left with a full cache beside the data a site's sign-in lives in."""
    for name in (
        "Default/Cache/Cache_Data",
        "Default/Code Cache/js",
        "GrShaderCache",
        "component_crx_cache",
        "WasmTtsEngine",
    ):
        (profile / name).mkdir(parents=True)
        (profile / name / "entry").write_bytes(b"x" * 4096)
    (profile / "atlas-page.json").write_text('{"url": "https://example.com/"}')
    (profile / "Default" / "Local Storage").mkdir()
    (profile / "Default" / "Local Storage" / "site").write_bytes(b"kept")


def test_a_chrome_starting_on_a_profile_drops_its_old_caches_and_keeps_sign_ins(
    tmp_path: Path,
) -> None:
    profile = tmp_path / "browser-profile"
    cached_profile(profile)

    async def start_and_close() -> None:
        chrome = Chrome(profile, headless=True)
        await chrome.start()
        await chrome.close()

    asyncio.run(start_and_close())

    assert not (profile / "Default/Cache/Cache_Data/entry").exists()
    assert not (profile / "Default/Code Cache/js/entry").exists()
    assert not (profile / "GrShaderCache/entry").exists()
    assert not (profile / "component_crx_cache/entry").exists()
    assert not (profile / "WasmTtsEngine/entry").exists()
    assert (profile / "atlas-page.json").is_file()
    assert (profile / "Default" / "Local Storage" / "site").read_bytes() == b"kept"


def test_the_service_starting_drops_every_tasks_caches(tmp_path: Path) -> None:
    tasks = [tmp_path / "tasks" / name / "browser-profile" for name in ("a" * 64, "b" * 64)]
    for profile in tasks:
        cached_profile(profile)

    app = create_app(data_dir=tmp_path, key_hash=hash_of("k"), headless=True)
    with TestClient(app, headers={"Authorization": "Bearer k"}):
        pass

    for profile in tasks:
        assert not (profile / "Default/Cache").exists()
        assert not (profile / "GrShaderCache").exists()
        assert (profile / "atlas-page.json").is_file()
        assert (profile / "Default" / "Local Storage" / "site").read_bytes() == b"kept"
