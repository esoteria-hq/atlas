"""Local speech models install once, are shared by every feature, and a failed download can be
retried."""

import asyncio
import hashlib
import io
import tarfile
from pathlib import Path

import httpx
import pytest

from atlas import local_models, paths
from atlas.speech_models import LocalModel, Pinned
from tests.waits import HANG_GUARD


def _archive() -> bytes:
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as tar:
        content = b"#!/bin/sh\nexit 0\n"
        info = tarfile.TarInfo("runtime/bin/nemo-speech")
        info.size = len(content)
        info.mode = 0o755
        tar.addfile(info, io.BytesIO(content))
    return output.getvalue()


def _pinned(name: str, body: bytes) -> Pinned:
    return Pinned(
        name, f"https://models.example/{name}", len(body), hashlib.sha256(body).hexdigest()
    )


PARAKEET = LocalModel("parakeet", "Parakeet", _pinned("parakeet.gguf", b"parakeet"))
DIARIZER = LocalModel("diarizer", "Diarizer", _pinned("diarizer.gguf", b"diarizer"))


@pytest.fixture
def assets(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    bodies = {
        "runtime.tar.gz": _archive(),
        "parakeet.gguf": b"parakeet",
        "diarizer.gguf": b"diarizer",
    }
    runtime = _pinned("runtime.tar.gz", bodies["runtime.tar.gz"])
    monkeypatch.setattr(local_models, "_runtime", lambda: runtime)
    return bodies


def test_pinned_models_are_kept_for_the_next_feature_that_runs_them(
    assets: dict[str, bytes],
) -> None:
    fetched: list[str] = []

    def request(query: httpx.Request) -> httpx.Response:
        name = Path(query.url.path).name
        fetched.append(name)
        return httpx.Response(200, content=assets[name])

    async def exercise() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            installed, concurrent = await asyncio.gather(
                local_models.install(PARAKEET, DIARIZER, http=client),
                local_models.install(PARAKEET, DIARIZER, http=client),
            )
            assert installed.executable.read_bytes() == b"#!/bin/sh\nexit 0\n"
            assert installed.weights(PARAKEET).read_bytes() == b"parakeet"
            assert installed.weights(DIARIZER).read_bytes() == b"diarizer"
            assert concurrent == installed
            assert await local_models.install(PARAKEET, DIARIZER, http=client) == installed

    asyncio.run(exercise())
    assert fetched == ["runtime.tar.gz", "parakeet.gguf", "diarizer.gguf"]


def test_stopping_a_download_leaves_the_model_available_to_retry(assets: dict[str, bytes]) -> None:
    async def exercise() -> None:
        downloading = asyncio.Event()

        async def request(query: httpx.Request) -> httpx.Response:
            name = Path(query.url.path).name
            if name == "parakeet.gguf" and not downloading.is_set():
                downloading.set()
                await asyncio.Event().wait()
            return httpx.Response(200, content=assets[name])

        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            pending = asyncio.create_task(local_models.install(PARAKEET, DIARIZER, http=client))
            await asyncio.wait_for(downloading.wait(), HANG_GUARD)
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending
            assert not (paths.local_models_dir() / "parakeet.gguf").exists()
            assert not list(paths.local_models_dir().glob("*.partial"))
            installed = await asyncio.wait_for(
                local_models.install(PARAKEET, DIARIZER, http=client), HANG_GUARD
            )
            assert installed.weights(PARAKEET).read_bytes() == b"parakeet"

    asyncio.run(exercise())


def test_model_checksum_failure_leaves_no_partial_file(assets: dict[str, bytes]) -> None:
    broken = True

    def request(query: httpx.Request) -> httpx.Response:
        name = Path(query.url.path).name
        body = b"damaged!" if broken and name == "parakeet.gguf" else assets[name]
        return httpx.Response(200, content=body)

    async def exercise() -> None:
        nonlocal broken
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            with pytest.raises(
                local_models.LocalModelsUnavailable, match="expected size or checksum"
            ):
                await local_models.install(PARAKEET, DIARIZER, http=client)
            assert not (paths.local_models_dir() / "parakeet.gguf").exists()
            assert not list(paths.local_models_dir().glob("*.partial"))
            broken = False
            installed = await local_models.install(PARAKEET, DIARIZER, http=client)
            assert installed.weights(PARAKEET).read_bytes() == b"parakeet"

    asyncio.run(exercise())


def test_what_the_first_local_meetings_downloaded_is_not_downloaded_again(
    assets: dict[str, bytes],
) -> None:
    old = paths.local_models_dir() / "meetings"
    (old / "runtime" / "bin").mkdir(parents=True)
    (old / "runtime" / "bin" / "nemo-speech").write_bytes(b"#!/bin/sh\nexit 0\n")
    (old / "runtime" / "bin" / "nemo-speech").chmod(0o755)
    (old / "parakeet.gguf").write_bytes(b"parakeet")
    fetched: list[str] = []

    def request(query: httpx.Request) -> httpx.Response:
        fetched.append(Path(query.url.path).name)
        return httpx.Response(200, content=assets[Path(query.url.path).name])

    async def exercise() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            installed = await local_models.install(PARAKEET, DIARIZER, http=client)
            assert installed.weights(PARAKEET).read_bytes() == b"parakeet"

    asyncio.run(exercise())
    assert fetched == ["diarizer.gguf"]
    assert not old.exists()


def test_a_model_reads_downloading_then_installed_and_a_failure_is_retried_when_a_press_asks(
    assets: dict[str, bytes],
) -> None:
    broken = True
    states: list[str] = []
    models = local_models.LocalModels()

    def request(query: httpx.Request) -> httpx.Response:
        states.append(models.state(PARAKEET))
        if broken:
            return httpx.Response(503)
        return httpx.Response(200, content=assets[Path(query.url.path).name])

    async def exercise() -> None:
        nonlocal broken
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            assert models.state(PARAKEET) == "missing"
            with pytest.raises(local_models.LocalModelsUnavailable):
                await models.fetch(PARAKEET, http=client)
            assert models.state(PARAKEET) == "failed"
            broken = False
            await models.fetch(PARAKEET, http=client)
            assert models.state(PARAKEET) == "installed"

    asyncio.run(exercise())
    assert states[0] == "downloading"


def test_a_stopped_downloads_leftovers_are_cleared_before_the_next_install(
    assets: dict[str, bytes],
) -> None:
    folder = paths.local_models_dir()
    (folder / "meetings").mkdir(parents=True)
    (folder / "meetings" / "tmpa1b2.partial").write_bytes(b"half a model")
    (folder / "tmpc3d4.partial").write_bytes(b"half a model")
    (folder / ".runtime-e5f6" / "runtime").mkdir(parents=True)

    def request(query: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=assets[Path(query.url.path).name])

    async def exercise() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            await local_models.install(PARAKEET, http=client)

    asyncio.run(exercise())
    left = sorted(entry.name for entry in folder.iterdir() if not entry.name.startswith(".install"))
    assert left == ["parakeet.gguf", "runtime"]


def test_what_the_first_local_meetings_downloaded_is_on_disk_before_any_install(
    assets: dict[str, bytes],
) -> None:
    old = paths.local_models_dir() / "meetings"
    (old / "runtime" / "bin").mkdir(parents=True)
    (old / "runtime" / "bin" / "nemo-speech").write_bytes(b"#!/bin/sh\nexit 0\n")
    (old / "runtime" / "bin" / "nemo-speech").chmod(0o755)
    (old / "parakeet.gguf").write_bytes(b"parakeet")

    assert local_models.on_disk(PARAKEET) is not None
    assert local_models.LocalModels().state(PARAKEET) == "installed"


def test_a_test_never_downloads_the_real_runtime_or_model() -> None:
    with pytest.raises(local_models.LocalModelsUnavailable):
        asyncio.run(asyncio.wait_for(local_models.install(), HANG_GUARD))


def test_a_failed_download_is_tried_again_within_a_minute_without_a_press(
    assets: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    tried: list[float] = []
    now = 0.0

    def request(query: httpx.Request) -> httpx.Response:
        tried.append(now)
        return httpx.Response(503)

    monkeypatch.setattr(
        local_models, "_network", lambda: httpx.AsyncClient(transport=httpx.MockTransport(request))
    )
    models = local_models.LocalModels()

    async def exercise() -> None:
        nonlocal now
        for now in (0.0, 20.0, 60.0):
            await models.keep_ready(PARAKEET, desktop_on_line=True, now=now)

    asyncio.run(exercise())
    assert tried == [0.0, 60.0]


def test_the_download_line_is_logged_only_when_something_is_fetched(
    assets: dict[str, bytes], caplog: pytest.LogCaptureFixture
) -> None:
    def request(query: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=assets[Path(query.url.path).name])

    async def exercise() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            await local_models.install(PARAKEET, http=client)
            caplog.clear()
            await local_models.install(PARAKEET, http=client)
            assert "Downloading" not in caplog.text
            await local_models.install(PARAKEET, DIARIZER, http=client)
            assert "Downloading" in caplog.text

    with caplog.at_level("INFO", logger="atlas.local_models"):
        asyncio.run(exercise())
