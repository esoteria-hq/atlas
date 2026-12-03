"""Install the pinned local meeting runtime and weights when the first recording needs them."""

import asyncio
import fcntl
import hashlib
import os
import platform
import tarfile
import tempfile
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, nullcontext, suppress
from dataclasses import dataclass
from pathlib import Path

import httpx

from atlas import paths


@dataclass(frozen=True)
class MeetingModel:
    executable: Path
    parakeet: Path
    diarizer: Path


class MeetingModelUnavailable(RuntimeError):
    """A recording needs local assets Atlas could not prepare."""


@dataclass(frozen=True)
class _Asset:
    name: str
    url: str
    size: int
    sha256: str

    def present(self, path: Path) -> bool:
        return path.is_file() and path.stat().st_size == self.size


_VERSION = "0.3.1"
_RUNTIMES = {
    ("linux", "x86_64"): (
        9620111,
        "3613e32436ed8a760b6faafdb70121c53fe2a39341df33182fd946685d712e68",
    ),
    ("linux", "aarch64"): (
        9075313,
        "8d419001d733b0bda8611b38be3f4db13df2efe01d7f56c9be75f140877afdb5",
    ),
    ("macos", "x86_64"): (
        7754922,
        "4cbb90da580458391f768f4f3c4cb3650b0e5837972f06a84e231923577bbc1a",
    ),
    ("macos", "aarch64"): (
        6907071,
        "d829fedaf29a397c7ce2ff86761c465323efdeab1c61851e2b249cf8e8f85122",
    ),
}
_PARAKEET = _Asset(
    "parakeet-tdt-0.6b-v3.q8_0.gguf",
    "https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3/resolve/"
    "541d1f99c6b0c3cd0b11a95167540bb8edefd82b/parakeet-tdt-0.6b-v3.q8_0.gguf",
    713975456,
    "e3880d0aaaaf2c308ea2c35016b2b895c423eb3fda924c1b463d1c19b7f4d32e",
)
_DIARIZER = _Asset(
    "Nemotron-3-Diarization.q8_0.gguf",
    "https://huggingface.co/nvidia/Nemotron-3-Diarization/resolve/"
    "52a432672732425e4c19765b9fec9b5810e6f4ba/Nemotron-3-Diarization.q8_0.gguf",
    107012128,
    "08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1",
)


def _assets() -> tuple[_Asset, _Asset, _Asset]:
    system = platform.system().lower().replace("darwin", "macos")
    machine = platform.machine().lower().replace("arm64", "aarch64").replace("amd64", "x86_64")
    pin = _RUNTIMES.get((system, machine))
    if pin is None:
        raise MeetingModelUnavailable(
            "Local meeting transcription needs a Mac or Linux engine on ARM64 or x86-64."
        )
    name = f"nemo-speech-{_VERSION}-{system}-{machine}-cpu.tar.gz"
    url = f"https://github.com/NVIDIA/NeMo-Speech.cpp/releases/download/v{_VERSION}/{name}"
    return _Asset(name, url, *pin), _PARAKEET, _DIARIZER


async def meeting_model(*, http: httpx.AsyncClient | None = None) -> MeetingModel:
    """Get verified local assets. A cancelled download leaves its complete assets reusable."""
    archive, parakeet, diarizer = _assets()
    root = paths.meeting_models_dir()
    runtime = root / archive.name.removesuffix(".tar.gz")
    model = MeetingModel(
        runtime / "bin" / "nemo-speech", root / parakeet.name, root / diarizer.name
    )
    try:
        async with _install_lock(root):
            needs_runtime = not _runnable(model.executable)
            missing = tuple(
                (asset, target)
                for asset, target in ((parakeet, model.parakeet), (diarizer, model.diarizer))
                if not asset.present(target)
            )
            if needs_runtime or missing:
                client = nullcontext(http) if http is not None else httpx.AsyncClient(timeout=60)
                async with client as fetcher:
                    if needs_runtime:
                        await _install_runtime(fetcher, archive, runtime)
                    for asset, target in missing:
                        await _download(fetcher, asset, target)
    except (OSError, httpx.HTTPError, tarfile.TarError):
        raise MeetingModelUnavailable(
            "Atlas couldn't prepare the local meeting model. "
            "Check the engine's connection and disk space, then retry."
        ) from None
    return model


def _runnable(executable: Path) -> bool:
    return executable.is_file() and os.access(executable, os.X_OK)


@asynccontextmanager
async def _install_lock(root: Path) -> AsyncGenerator[None]:
    await asyncio.to_thread(root.mkdir, mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(root / ".install.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                await asyncio.sleep(0.05)  # noqa: TID251 - waits on a file lock another process holds
        yield
    finally:
        os.close(descriptor)


async def _download(http: httpx.AsyncClient, asset: _Asset, target: Path) -> None:
    descriptor, temporary = tempfile.mkstemp(dir=target.parent, suffix=".partial")
    digest, size = hashlib.sha256(), 0
    bad_copy = MeetingModelUnavailable(
        f"{asset.name} did not match Atlas's expected size or checksum. Retry the download."
    )
    try:
        with os.fdopen(descriptor, "wb") as file:
            async with http.stream("GET", asset.url, follow_redirects=True) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes(chunk_size=1024 * 1024):
                    size += len(chunk)
                    if size > asset.size:
                        raise bad_copy
                    digest.update(chunk)
                    file.write(chunk)
        if size != asset.size or digest.hexdigest() != asset.sha256:
            raise bad_copy
        os.replace(temporary, target)
    finally:
        with suppress(FileNotFoundError):
            os.unlink(temporary)


async def _install_runtime(http: httpx.AsyncClient, archive: _Asset, target: Path) -> None:
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".runtime-") as temporary:
        staging = Path(temporary)
        package = staging / archive.name
        await _download(http, archive, package)
        unpacked = asyncio.get_running_loop().run_in_executor(None, _unpack, package, target)
        try:
            await asyncio.shield(unpacked)
        except asyncio.CancelledError:
            # Keep the archive and install lock until the worker stops using them.
            with suppress(Exception):
                await unpacked
            raise


def _unpack(package: Path, target: Path) -> None:
    with tarfile.open(package, "r:gz") as contents:
        contents.extractall(path=package.parent, filter="data")
    unpacked = package.parent / target.name
    if not _runnable(unpacked / "bin" / "nemo-speech"):
        raise MeetingModelUnavailable(
            "Atlas couldn't find the executable in the local meeting runtime."
        )
    if target.exists() or target.is_symlink():
        target.rename(package.parent / "previous")
    unpacked.rename(target)
