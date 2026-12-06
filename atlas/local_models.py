"""The local speech models on this computer: the pinned NeMo-Speech.cpp runtime and the models
`speech_models` declares, downloaded once into the profile's `models/` folder, checked against
their pinned size and SHA-256, and shared by every feature that runs them (Dictate and Compose,
meetings). `install` fetches what is missing; `on_disk` says, without fetching, whether a model is
there; `LocalModels` is the one owner of what each model is doing in this engine (installed,
downloading, missing, failed), which the background download and a press read."""

import asyncio
import hashlib
import logging
import os
import platform
import shutil
import tarfile
import tempfile
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, nullcontext, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import httpx

from atlas import paths
from atlas.file_locks import LockFile
from atlas.speech_models import RUNTIME_VERSION, RUNTIMES, LocalModel, Pinned

logger = logging.getLogger(__name__)

# How long after a failed download the background download tries again unprompted; a press asks
# for it at once (`LocalModels.want`).
RETRY_AFTER = 300.0

type ModelState = Literal["installed", "downloading", "missing", "failed", "unsupported"]


class LocalModelsUnavailable(RuntimeError):
    """Atlas couldn't prepare a local model; the message says why in the user's words."""


@dataclass(frozen=True)
class Installed:
    """The runtime and the models asked for, each complete on disk."""

    executable: Path
    folder: Path

    def weights(self, model: LocalModel) -> Path:
        return self.folder / model.weights.name

    async def run(self, *args: str) -> None:
        """The runtime with `args`, waited for; killed if the caller is cancelled. Raises
        RuntimeError when it exits with an error."""
        process = await asyncio.create_subprocess_exec(
            str(self.executable),
            *args,
            env=paths.program_environment(),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            status = await process.wait()
        except asyncio.CancelledError:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()
            raise
        if status:
            raise RuntimeError(f"Local speech {args[0]} exited with status {status}")


def location() -> Installed:
    """Where the runtime and the models go on this computer, there or not. Raises
    LocalModelsUnavailable where no runtime is pinned for it."""
    return _where(_runtime())


def on_disk(*models: LocalModel) -> Installed | None:
    """The runtime and `models` when each is complete on disk; None when one is missing or no
    runtime is pinned for this computer. Reads only the files' sizes, so it never waits."""
    try:
        archive = _runtime()
    except LocalModelsUnavailable:
        return None
    installed = _where(archive)
    present = _runnable(installed.executable) and all(
        _present(model.weights, installed.weights(model)) for model in models
    )
    return installed if present else None


async def install(*models: LocalModel, http: httpx.AsyncClient | None = None) -> Installed:
    """The runtime and `models`, downloading and checking whatever is missing. Two installs at
    once, in this engine or another, fetch each file once; a cancelled one keeps the files it
    finished. Raises LocalModelsUnavailable."""
    archive = _runtime()
    installed = _where(archive)
    runtime = installed.executable.parent.parent
    try:
        async with _install_lock(installed.folder):
            await asyncio.to_thread(_adopt_meeting_folder, installed.folder)
            needs_runtime = not _runnable(installed.executable)
            missing = [
                (model.weights, installed.weights(model))
                for model in dict.fromkeys(models)
                if not _present(model.weights, installed.weights(model))
            ]
            if needs_runtime or missing:
                client = nullcontext(http) if http is not None else httpx.AsyncClient(timeout=60)
                async with client as fetcher:
                    if needs_runtime:
                        await _install_runtime(fetcher, archive, runtime)
                    for pinned, target in missing:
                        await _download(fetcher, pinned, target)
    except (OSError, httpx.HTTPError, tarfile.TarError):
        raise LocalModelsUnavailable(
            "Atlas couldn't download its speech model. "
            "Check the engine's connection and disk space, then retry."
        ) from None
    return installed


class LocalModels:
    """What each local model is doing in this engine. On disk is read from the files every time;
    this keeps only what the files can't say: a download going, the last one failing, and a
    model a press asked for."""

    def __init__(self) -> None:
        self._downloading: dict[str, int] = {}
        # The models whose last download failed.
        self._failed: set[str] = set()
        # When the background download may try each failed model again unasked (epoch seconds).
        self._next_try: dict[str, float] = {}
        self._wanted: set[str] = set()

    def state(self, model: LocalModel) -> ModelState:
        if on_disk(model) is not None:
            return "installed"
        try:
            _runtime()
        except LocalModelsUnavailable:
            return "unsupported"
        if self._downloading.get(model.id):
            return "downloading"
        return "failed" if model.id in self._failed else "missing"

    def want(self, model: LocalModel) -> None:
        """Someone needs `model` now (a press): the next `keep_ready` fetches it, even right
        after a failure."""
        self._wanted.add(model.id)

    async def fetch(self, *models: LocalModel, http: httpx.AsyncClient | None = None) -> Installed:
        """`install`, with `models` read as downloading meanwhile and failed if it raises."""
        for model in models:
            self._downloading[model.id] = self._downloading.get(model.id, 0) + 1
        try:
            installed = await install(*models, http=http)
        except LocalModelsUnavailable:
            self._failed.update(model.id for model in models)
            raise
        else:
            self._failed.difference_update(model.id for model in models)
            return installed
        finally:
            for model in models:
                self._downloading[model.id] -= 1

    async def keep_ready(self, model: LocalModel, *, desktop_on_line: bool, now: float) -> None:
        """One look of the background download at `now` (epoch seconds): fetch `model` when it
        isn't on disk and a press wants it, or a desktop is on the line (so never behind the first
        launch's setup screen, whose app connects only once setup is done), unless its last
        download here failed less than `RETRY_AFTER` ago and no press has asked since."""
        wanted = model.id in self._wanted
        state = self.state(model)
        if state in ("installed", "unsupported", "downloading") or not (wanted or desktop_on_line):
            return
        if not wanted and now < self._next_try.get(model.id, now):
            return
        self._wanted.discard(model.id)
        logger.info("Downloading the local speech model %s", model.id)
        try:
            await self.fetch(model)
        except LocalModelsUnavailable as unavailable:
            self._next_try[model.id] = now + RETRY_AFTER
            logger.warning("Local speech model %s didn't download: %s", model.id, unavailable)
            return
        logger.info("Local speech model %s is ready", model.id)


# This engine's: the one the voice routes, meetings and the background download share.
ENGINE = LocalModels()


def _runtime() -> Pinned:
    system = platform.system().lower().replace("darwin", "macos")
    machine = platform.machine().lower().replace("arm64", "aarch64").replace("amd64", "x86_64")
    pin = RUNTIMES.get((system, machine))
    if pin is None:
        raise LocalModelsUnavailable(
            "Atlas's local speech needs a Mac or Linux engine on ARM64 or x86-64."
        )
    name = f"nemo-speech-{RUNTIME_VERSION}-{system}-{machine}-cpu.tar.gz"
    url = f"https://github.com/NVIDIA/NeMo-Speech.cpp/releases/download/v{RUNTIME_VERSION}/{name}"
    return Pinned(name, url, *pin)


def _where(archive: Pinned) -> Installed:
    folder = paths.local_models_dir()
    return Installed(folder / archive.name.removesuffix(".tar.gz") / "bin" / "nemo-speech", folder)


def _present(pinned: Pinned, path: Path) -> bool:
    return path.is_file() and path.stat().st_size == pinned.size


def _runnable(executable: Path) -> bool:
    return executable.is_file() and os.access(executable, os.X_OK)


def _adopt_meeting_folder(folder: Path) -> None:
    """Moves what the first local meetings downloaded into `models/meetings/` up into the shared
    folder, so it isn't downloaded again."""
    old = folder / "meetings"
    if not old.is_dir():
        return
    for entry in old.iterdir():
        if not entry.name.startswith(".") and not (folder / entry.name).exists():
            entry.rename(folder / entry.name)
    shutil.rmtree(old, ignore_errors=True)


@asynccontextmanager
async def _install_lock(root: Path) -> AsyncGenerator[None]:
    await asyncio.to_thread(root.mkdir, mode=0o700, parents=True, exist_ok=True)
    with LockFile(root / ".install.lock") as lock:
        while True:
            if lock.take(wait=False):
                break
            await asyncio.sleep(0.05)  # noqa: TID251 - waits on a file lock another process holds
        yield


async def _download(http: httpx.AsyncClient, pinned: Pinned, target: Path) -> None:
    descriptor, temporary = tempfile.mkstemp(dir=target.parent, suffix=".partial")
    digest, size = hashlib.sha256(), 0
    bad_copy = LocalModelsUnavailable(
        f"{pinned.name} did not match Atlas's expected size or checksum. Retry the download."
    )
    try:
        with os.fdopen(descriptor, "wb") as file:
            async with http.stream("GET", pinned.url, follow_redirects=True) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes(chunk_size=1024 * 1024):
                    size += len(chunk)
                    if size > pinned.size:
                        raise bad_copy
                    digest.update(chunk)
                    file.write(chunk)
        if size != pinned.size or digest.hexdigest() != pinned.sha256:
            raise bad_copy
        os.replace(temporary, target)
    finally:
        with suppress(FileNotFoundError):
            os.unlink(temporary)


async def _install_runtime(http: httpx.AsyncClient, archive: Pinned, target: Path) -> None:
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".runtime-") as temporary:
        staging = Path(temporary)
        package = staging / archive.name
        await _download(http, archive, package)
        unpacked = asyncio.get_running_loop().run_in_executor(None, _unpack, package, target)
        try:
            await asyncio.shield(unpacked)
        except asyncio.CancelledError:
            with suppress(Exception):
                await unpacked
            raise


def _unpack(package: Path, target: Path) -> None:
    with tarfile.open(package, "r:gz") as contents:
        contents.extractall(path=package.parent, filter="data")
    unpacked = package.parent / target.name
    if not _runnable(unpacked / "bin" / "nemo-speech"):
        raise LocalModelsUnavailable("Atlas couldn't find the program in its local speech runtime.")
    if target.exists() or target.is_symlink():
        target.rename(package.parent / "previous")
    unpacked.rename(target)
