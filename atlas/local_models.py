"""The local speech models on this computer: the pinned NeMo-Speech.cpp runtime and the models
`speech_models` declares, downloaded once into the profile's `models/` folder and checked against
their pinned size and SHA-256."""

import asyncio
import hashlib
import logging
import os
import platform
import shutil
import tarfile
import tempfile
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager, nullcontext, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import httpx

from atlas import paths, speech_models
from atlas.file_locks import LockFile
from atlas.speech_models import RUNTIME_VERSION, RUNTIMES, LocalModel, Pinned

logger = logging.getLogger(__name__)

# A failed download waits this long before it is tried again, twice as long after each failure
# in a row, up to `RETRY_LONGEST`; one that arrived wrong (it would again) waits the longest, and
# a press may cut that wait short only once.
RETRY_AFTER = 30.0
RETRY_LONGEST = 3600.0

type ModelState = Literal["installed", "downloading", "missing", "failed", "unsupported"]
# Told the bytes an install has received so far and the bytes it fetches in all.
type Progress = Callable[[int, int], None]


class LocalModelsUnavailable(RuntimeError):
    """Atlas couldn't prepare a local model; the message says why in the user's words."""


class BadCopy(LocalModelsUnavailable):
    """A download arrived, but not the pinned size or checksum."""


@dataclass(frozen=True)
class Installed:
    executable: Path
    folder: Path
    device: str = "cpu"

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
    runtime is pinned for this computer. Reads only the files' sizes, after moving in what the
    first local meetings downloaded, so it never waits."""
    try:
        archive = _runtime()
    except LocalModelsUnavailable:
        return None
    installed = _where(archive)
    _adopt_meeting_folder(installed.folder)
    present = _runnable(installed.executable) and all(
        _present(model.weights, installed.weights(model)) for model in models
    )
    return installed if present else None


async def install(
    *models: LocalModel, http: httpx.AsyncClient | None = None, progress: Progress | None = None
) -> Installed:
    """The runtime and `models`, downloading and checking whatever is missing, telling `progress`
    how far it has got. Two installs at once, in this engine or another, fetch each file once; a
    cancelled one keeps the files it finished. Raises LocalModelsUnavailable."""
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
            going_on = {_partial(target).name for _, target in missing}
            await asyncio.to_thread(_clear_unfinished, installed.folder, going_on)
            if needs_runtime or missing:
                names = [archive.name] * needs_runtime + [pinned.name for pinned, _ in missing]
                logger.info("Downloading the local speech files %s", ", ".join(names))
                total = sum(pinned.size for pinned, _ in missing) + (
                    archive.size if needs_runtime else 0
                )
                received = _Received(total, progress)
                client = nullcontext(http) if http is not None else _network()
                async with client as fetcher:
                    if needs_runtime:
                        await _install_runtime(fetcher, archive, runtime, received)
                    for pinned, target in missing:
                        await _download(fetcher, pinned, target, received)
                logger.info("Downloaded the local speech files %s", ", ".join(names))
    except (OSError, httpx.HTTPError, tarfile.TarError):
        raise LocalModelsUnavailable(
            "Atlas couldn't download its speech model. "
            "Check the engine's connection and disk space, then retry."
        ) from None
    return installed


class LocalModels:
    """What each local model is doing in this engine. On disk is read from the files every time;
    this keeps only what the files can't say: a download going and how far it has got, the last
    one failing, a model a press asked for, and one the user stopped downloading (which the
    background download leaves alone until someone asks for it again)."""

    def __init__(self) -> None:
        self._downloading: dict[str, int] = {}
        self._progress: dict[str, tuple[int, int]] = {}
        # The downloads the user started or the background download runs, one per model.
        self._tasks: dict[str, asyncio.Task[LocalModelsUnavailable | None]] = {}
        self._failed: set[str] = set()
        self._failures: dict[str, int] = {}
        self._next_try: dict[str, float] = {}
        self._wanted: set[str] = set()
        self._tried_at: dict[str, float] = {}
        self._bad_copy: set[str] = set()
        self._broken: set[str] = set()
        self._stopped: set[str] = set()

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

    def progress(self, model: LocalModel) -> tuple[int, int] | None:
        """The bytes `model`'s download has received and the bytes it fetches in all, the
        runtime's among them on a first download; None while none is going."""
        return self._progress.get(model.id) if self._downloading.get(model.id) else None

    def want(self, model: LocalModel, now: float | None = None) -> bool:
        """Someone needs `model` (a press at `now`, epoch seconds, or a file): the next
        `keep_ready` fetches it, even while a failure's wait runs or after the user stopped its
        download, once `RETRY_AFTER` has passed since the last try, so presses can't make a failing
        download start again every few seconds. Whether that is so at `now`: a press refused
        meanwhile can say to try again in a moment."""
        self._wanted.add(model.id)
        self._stopped.discard(model.id)
        return now is None or self._may_try(model, now)

    def broken(self, model: LocalModel, now: float) -> bool:
        """Whether `model`'s download came out wrong, and so did the extra try a press made of it
        meanwhile: until its wait runs out no press tries it again, as each try is a whole
        download."""
        return model.id in self._broken and now < self._next_try.get(model.id, now)

    def _may_try(self, model: LocalModel, now: float) -> bool:
        tried_at = self._tried_at.get(model.id, float("-inf"))
        return now - tried_at >= RETRY_AFTER and not self.broken(model, now)

    def start(self, model: LocalModel, *, http: httpx.AsyncClient | None = None) -> None:
        """Download `model` in this engine's background, unless it is on disk or already
        downloading; how it goes is read from `state` and `progress`."""
        self._stopped.discard(model.id)
        if model.id in self._tasks or on_disk(model) is not None:
            return
        self._downloading[model.id] = self._downloading.get(model.id, 0) + 1
        task = asyncio.create_task(self._fetched(model, http))
        self._tasks[model.id] = task
        task.add_done_callback(lambda done: self._finish_task(model.id, done))

    def _finish_task(
        self, model_id: str, task: asyncio.Task[LocalModelsUnavailable | None]
    ) -> None:
        self._downloading[model_id] = max(0, self._downloading.get(model_id, 0) - 1)
        if not self._downloading[model_id]:
            self._progress.pop(model_id, None)
        if self._tasks.get(model_id) is task:
            self._tasks.pop(model_id, None)

    async def downloaded(self, model: LocalModel) -> LocalModelsUnavailable | None:
        """Returns once `model`'s download, if one is going, has ended, with the failure if it
        failed."""
        task = self._tasks.get(model.id)
        if task is None:
            return None
        await asyncio.wait([task])
        return None if task.cancelled() else task.result()

    async def cancel(self, model: LocalModel) -> None:
        """Stop `model`'s download: nothing half-fetched stays, and the background download leaves
        it until someone asks for it again."""
        self._stopped.add(model.id)
        self._wanted.discard(model.id)
        task = self._tasks.get(model.id)
        if task is not None:
            task.cancel()
            await asyncio.wait([task])
        try:
            folder = location().folder
        except LocalModelsUnavailable:
            return
        async with _install_lock(folder):
            await asyncio.to_thread(_partial(folder / model.weights.name).unlink, missing_ok=True)

    async def delete(self, model: LocalModel) -> None:
        """`model`'s weights gone from this computer, its download stopped first; the runtime
        and the other models stay. Deleting one that isn't there changes nothing."""
        await self.cancel(model)
        try:
            folder = location().folder
        except LocalModelsUnavailable:
            return
        async with _install_lock(folder):
            await asyncio.to_thread((folder / model.weights.name).unlink, missing_ok=True)
            await asyncio.to_thread(_partial(folder / model.weights.name).unlink, missing_ok=True)
        self._failed.discard(model.id)
        self._failures.pop(model.id, None)
        self._bad_copy.discard(model.id)
        self._broken.discard(model.id)
        self._next_try.pop(model.id, None)

    async def fetch(self, *models: LocalModel, http: httpx.AsyncClient | None = None) -> Installed:
        """`install`, with `models` read as downloading meanwhile, how far it has got kept for
        `progress`, and failed if it raises."""
        for model in models:
            self._downloading[model.id] = self._downloading.get(model.id, 0) + 1

        def received(done: int, total: int) -> None:
            for model in models:
                self._progress[model.id] = (done, total)

        try:
            installed = await install(*models, http=http, progress=received)
        except LocalModelsUnavailable:
            self._failed.update(model.id for model in models)
            raise
        else:
            self._failed.difference_update(model.id for model in models)
            return installed
        finally:
            for model in models:
                self._downloading[model.id] -= 1
                if not self._downloading[model.id]:
                    self._progress.pop(model.id, None)

    async def _fetched(
        self, model: LocalModel, http: httpx.AsyncClient | None
    ) -> LocalModelsUnavailable | None:
        try:
            if http is None:
                await self.fetch(model)
            else:
                await self.fetch(model, http=http)
        except LocalModelsUnavailable as unavailable:
            return unavailable
        else:
            return None

    async def keep_ready(
        self,
        model: LocalModel,
        *,
        desktop_on_line: bool,
        now: float,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        """One look of the background download at `now` (epoch seconds): fetch `model` when it
        isn't on disk and a press wants it, or a desktop is on the line, unless its last download
        here failed and its wait (`RETRY_AFTER`, doubling) hasn't run out and no press asked, or
        the user stopped it."""
        wanted = model.id in self._wanted and self._may_try(model, now)
        state = self.state(model)
        if state in ("installed", "unsupported", "downloading") or not (wanted or desktop_on_line):
            return
        if not wanted and (model.id in self._stopped or now < self._next_try.get(model.id, now)):
            return
        pressed_after_bad_copy = model.id in self._bad_copy and now < self._next_try.get(
            model.id, now
        )
        self._wanted.discard(model.id)
        self._tried_at[model.id] = now
        self._broken.discard(model.id)
        self.start(model, http=http)
        unavailable = await self.downloaded(model)
        if unavailable is not None:
            failures = self._failures[model.id] = self._failures.get(model.id, 0) + 1
            wait = min(RETRY_AFTER * 2 ** (failures - 1), RETRY_LONGEST)
            if isinstance(unavailable, BadCopy):
                wait = RETRY_LONGEST
                self._bad_copy.add(model.id)
                if pressed_after_bad_copy:
                    self._broken.add(model.id)
            else:
                self._bad_copy.discard(model.id)
            self._next_try[model.id] = now + wait
            logger.warning(
                "Local speech model %s didn't download (%s); trying again in %d s",
                model.id,
                unavailable,
                wait,
            )
        elif self.state(model) == "installed":
            self._failures.pop(model.id, None)
            self._bad_copy.discard(model.id)


def drop_unfinished(*kept: LocalModel) -> None:
    """Deletes the partial files of the local models no feature here hears with any more but
    `kept`'s (up to 700 MB a download stopped midway leaves), unless an install is running."""
    folder = paths.local_models_dir()
    if not folder.is_dir():
        return
    with LockFile(folder / ".install.lock") as lock:
        if not lock.take(wait=False):
            return
        for model in speech_models.LOCAL_MODELS:
            if model not in kept:
                _partial(folder / model.weights.name).unlink(missing_ok=True)


def _network() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=60)


def runtime_supported(system: str | None = None, machine: str | None = None) -> bool:
    """Whether Atlas ships a pinned local speech runtime for this OS and CPU architecture."""
    return speech_models.runtime_supported(system, machine)


def _runtime() -> Pinned:
    system = platform.system().lower().replace("darwin", "macos")
    machine = platform.machine().lower().replace("arm64", "aarch64").replace("amd64", "x86_64")
    pin = RUNTIMES.get((system, machine))
    if pin is None:
        raise LocalModelsUnavailable(
            "Atlas's local speech needs a Mac or Linux engine on ARM64 or x86-64."
        )
    backend, size, sha256 = pin
    name = f"nemo-speech-{RUNTIME_VERSION}-{system}-{machine}-{backend}.tar.gz"
    url = f"https://github.com/NVIDIA/NeMo-Speech.cpp/releases/download/v{RUNTIME_VERSION}/{name}"
    return Pinned(name, url, size, sha256)


def _where(archive: Pinned) -> Installed:
    folder = paths.local_models_dir()
    stem = archive.name.removesuffix(".tar.gz")
    device = "auto" if stem.endswith("-metal") else "cpu"
    return Installed(folder / stem / "bin" / "nemo-speech", folder, device)


def _present(pinned: Pinned, path: Path) -> bool:
    return path.is_file() and path.stat().st_size == pinned.size


def _runnable(executable: Path) -> bool:
    return executable.is_file() and os.access(executable, os.X_OK)


def _adopt_meeting_folder(folder: Path) -> None:
    old = folder / "meetings"
    if not old.is_dir():
        return
    for entry in old.iterdir():
        if not entry.name.startswith(".") and not entry.name.endswith(".partial"):
            with suppress(OSError):
                if not (folder / entry.name).exists():
                    entry.rename(folder / entry.name)
    shutil.rmtree(old, ignore_errors=True)


def _clear_unfinished(folder: Path, going_on: set[str]) -> None:
    """What a stopped download left, but for the partial files named in `going_on` and those of
    every model local features download, which their next install goes on from (each feature's
    install is its own): no install is running while the lock is held."""
    going_on = going_on | {
        _partial(folder / model.weights.name).name for model in speech_models.LOCAL_MODELS
    }
    for place in (folder, folder / "meetings"):
        if not place.is_dir():
            continue
        for entry in place.iterdir():
            if entry.name.endswith(".partial") and not (place == folder and entry.name in going_on):
                entry.unlink(missing_ok=True)
            elif entry.name.startswith(".runtime-") and entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)


@asynccontextmanager
async def _install_lock(root: Path) -> AsyncGenerator[None]:
    await asyncio.to_thread(root.mkdir, mode=0o700, parents=True, exist_ok=True)
    with LockFile(root / ".install.lock") as lock:
        while True:
            if lock.take(wait=False):
                break
            await asyncio.sleep(0.05)  # noqa: TID251 - waits on a file lock another process holds
        yield


def _partial(target: Path) -> Path:
    return target.with_name(f"{target.name}.partial")


class _Received:
    """The bytes one install has received, told to its `progress` as they arrive."""

    def __init__(self, total: int, progress: Progress | None) -> None:
        self._total = total
        self._progress = progress
        self.done = 0

    def set(self, done: int) -> None:
        self.done = done
        if self._progress is not None:
            self._progress(self.done, self._total)

    def add(self, size: int) -> None:
        self.done += size
        if self._progress is not None:
            self._progress(self.done, self._total)


class _StartAgain(Exception):
    """A download gone on from its partial file that has to start from the beginning."""


async def _download(
    http: httpx.AsyncClient, pinned: Pinned, target: Path, received: _Received
) -> None:
    """`pinned` into `target`, going on from what an earlier try left in its partial file when
    the host can send the rest. A partial file the host won't go on from, or that comes out wrong,
    is dropped and the file fetched whole at once; a whole copy that isn't the pinned size or
    checksum is dropped and raises BadCopy."""
    partial = _partial(target)
    have = partial.stat().st_size if partial.is_file() else 0
    if have >= pinned.size:
        partial.unlink()
        have = 0
    base = received.done
    try:
        await _fetch(http, pinned, partial, have, base, received)
    except _StartAgain:
        partial.unlink(missing_ok=True)
        received.set(base)
        await _fetch(http, pinned, partial, 0, base, received)
    os.replace(partial, target)


async def _fetch(
    http: httpx.AsyncClient,
    pinned: Pinned,
    partial: Path,
    have: int,
    base: int,
    received: _Received,
) -> None:
    bad_copy = BadCopy(
        f"{pinned.name} did not match Atlas's expected size or checksum. Retry the download."
    )
    headers = {"Range": f"bytes={have}-"} if have else {}
    async with http.stream("GET", pinned.url, headers=headers, follow_redirects=True) as response:
        status = response.status_code
        if have and 400 <= status < 500 and status not in (408, 429):
            raise _StartAgain  # a host busy for now (408, 429) fails the try and keeps the file
        response.raise_for_status()
        rest = response.status_code == 206 and response.headers.get("content-range", "").startswith(
            f"bytes {have}-"
        )
        digest = await asyncio.to_thread(_digest_of, partial) if rest else hashlib.sha256()
        size = have if rest else 0
        received.set(base + size)
        with partial.open("ab" if rest else "wb") as file:
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                received.add(len(chunk))
                if size > pinned.size:
                    break
                digest.update(chunk)
                file.write(chunk)
    if size != pinned.size or digest.hexdigest() != pinned.sha256:
        if rest:
            raise _StartAgain
        await asyncio.to_thread(partial.unlink)
        raise bad_copy


def _digest_of(path: Path):  # hashlib names no public type for a digest
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256")


async def _install_runtime(
    http: httpx.AsyncClient, archive: Pinned, target: Path, received: _Received
) -> None:
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".runtime-") as temporary:
        staging = Path(temporary)
        package = staging / archive.name
        await _download(http, archive, package, received)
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
