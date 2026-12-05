"""The engine's throwaway git repository takes a repository's history in as a bundle and as a pack,
and gives it back whole as a bundle."""

import asyncio
import os
import subprocess
from pathlib import Path

import pytest

from atlas.integrations.git_scratch import scratch


def _git(folder: Path, *arguments: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(folder), *arguments], capture_output=True, check=True, env=_GIT
    )
    return done.stdout.decode().strip()


_GIT = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Priya",
    "GIT_AUTHOR_EMAIL": "priya@example.com",
    "GIT_COMMITTER_NAME": "Priya",
    "GIT_COMMITTER_EMAIL": "priya@example.com",
}


def test_a_repositorys_history_goes_in_and_comes_back_whole(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    _git(source, "init", "-q", "-b", "main")
    (source / "plan.md").write_text("Northwind renews in March.\n")
    _git(source, "add", "plan.md")
    _git(source, "commit", "-q", "-m", "Plan")
    tip = _git(source, "rev-parse", "HEAD")
    _git(source, "bundle", "create", "-q", str(tmp_path / "main.bundle"), "main")

    async def through_two_scratches() -> bytes:
        async with scratch() as first:
            taken = await first.take_bundle((tmp_path / "main.bundle").read_bytes(), "main")
            pack = await first.pack(taken, [])
        async with scratch() as second:
            await second.take_pack(pack, {"main": tip})
            return await second.bundle("main")

    (tmp_path / "back.bundle").write_bytes(asyncio.run(through_two_scratches()))
    copy = tmp_path / "copy"
    _git(tmp_path, "clone", "-q", "-b", "main", str(tmp_path / "back.bundle"), str(copy))
    assert _git(copy, "rev-parse", "HEAD") == tip
    assert (copy / "plan.md").read_text() == "Northwind renews in March.\n"


def test_a_scratch_starts_whatever_the_engines_environment_says(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PATH", "/nowhere")

    async def started() -> None:
        async with scratch():
            pass

    asyncio.run(started())
