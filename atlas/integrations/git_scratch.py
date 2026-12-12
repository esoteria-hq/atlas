"""The engine's own throwaway git repository for a coding job's Repository: a bare repository in a
temporary folder, removed when the work is done, holding what GitHub sent (`github_git`) and what
the cloud computer's coding agent made, so the engine can bundle the history for the cloud
computer and check a job's work before pushing it. git runs with no hooks and no configuration but
its own, and never reaches a remote: everything comes in as a pack or a bundle. Raises
ScratchError when git refuses what it was given."""

import asyncio
import os
import subprocess
import sys
import tempfile
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from atlas import paths
from atlas.folder_delete import delete_folder

_SETTINGS = (
    f"core.hooksPath={os.devnull}",
    "core.fsmonitor=false",
    "protocol.allow=never",
    "protocol.file.allow=always",
    "transfer.fsckObjects=true",
)
_ENVIRONMENT = {
    "PATH": paths.PROGRAMS,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_TERMINAL_PROMPT": "0",
    "LANG": "C.UTF-8",
}


class ScratchError(Exception):
    """git refused what it was given (a broken pack, a bundle missing what it needs)."""


class Scratch:
    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._repository = folder / "repository.git"

    async def take_pack(self, pack: bytes, branches: dict[str, str]) -> None:
        """Keep `pack`'s objects, and each of `branches` (name to commit) as a branch."""
        await self._git("index-pack", "--stdin", "--fix-thin", given=pack)
        for name, sha in branches.items():
            await self._git("update-ref", f"refs/heads/{name}", sha)

    async def bundle(self, branch: str) -> bytes:
        """A bundle of `branch` and its whole history."""
        file = self._folder / "checkout.bundle"
        await self._git("bundle", "create", "-q", str(file), f"refs/heads/{branch}")
        return file.read_bytes()

    async def take_bundle(self, bundle: bytes, branch: str) -> str:
        """Keep `bundle`'s `branch` as `refs/work`; its commit. ScratchError when the bundle holds
        no such branch or needs commits this repository doesn't have."""
        file = self._folder / "work.bundle"
        file.write_bytes(bundle)
        await self._git("fetch", "-q", str(file), f"+refs/heads/{branch}:refs/work")
        return (await self._git("rev-parse", "refs/work")).decode().strip()

    async def descends(self, older: str, newer: str) -> bool:
        """Whether `newer` has `older` in its history (or is it)."""
        try:
            await self._git("merge-base", "--is-ancestor", older, newer)
        except ScratchError:
            return False
        return True

    async def touching(self, tip: str, excluded: list[str], folder: str) -> list[str]:
        """The commits behind `tip`, not behind any of `excluded`, that change anything under
        `folder`."""
        listed = await self._git(
            "rev-list", "--full-history", tip, *(f"^{sha}" for sha in excluded), "--", folder
        )
        return listed.decode().split()

    async def pack(self, tip: str, excluded: list[str]) -> bytes:
        """A thin pack of what `tip` has that none of `excluded` has."""
        wanted = "\n".join([tip, *(f"^{sha}" for sha in excluded)]) + "\n"
        return await self._git(
            "pack-objects",
            "--stdout",
            "--thin",
            "--revs",
            "--delta-base-offset",
            "-q",
            given=wanted.encode(),
        )

    async def _git(self, *arguments: str, given: bytes | None = None) -> bytes:
        settings = [part for setting in _SETTINGS for part in ("-c", setting)]
        command = [paths.program("git"), *settings, "-C", str(self._repository), *arguments]

        def run() -> subprocess.CompletedProcess[bytes]:
            win_env = {name: os.environ[name] for name in paths.windows_own() if name in os.environ}
            flags = (
                int(getattr(subprocess, "CREATE_NO_WINDOW", 0)) if sys.platform == "win32" else 0
            )
            return subprocess.run(
                command,
                input=given,
                capture_output=True,
                env={**win_env, **_ENVIRONMENT},
                timeout=600,
                creationflags=flags,
            )

        ran = await asyncio.to_thread(run)
        if ran.returncode != 0:
            said = ran.stderr.decode(errors="replace").strip().splitlines()[-1:] or [""]
            raise ScratchError(said[0][:300])
        return ran.stdout


@asynccontextmanager
async def scratch() -> AsyncGenerator[Scratch]:
    """An empty throwaway repository, removed at the end with everything in it."""
    folder = Path(tempfile.mkdtemp(prefix="atlas-coding-"))
    try:
        (folder / "repository.git").mkdir()
        made = Scratch(folder)
        await made._git("init", "-q", "--bare")  # pyright: ignore[reportPrivateUsage] - the scratch makes its own bare repository
        yield made
    finally:
        delete_folder(folder)
