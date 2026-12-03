"""Local meeting assets install once and a failed download can be retried."""

import asyncio
import hashlib
import io
import tarfile
from pathlib import Path

import httpx
import pytest

from atlas import paths
from atlas.voice import meeting_model as models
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


@pytest.fixture
def assets(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    bodies = {
        "runtime.tar.gz": _archive(),
        "parakeet.gguf": b"parakeet",
        "diarizer.gguf": b"diarizer",
    }
    manifest = tuple(
        models._Asset(  # pyright: ignore[reportPrivateUsage] - test pins for small HTTP fixtures
            name, f"https://models.example/{name}", len(body), hashlib.sha256(body).hexdigest()
        )
        for name, body in bodies.items()
    )
    monkeypatch.setattr(models, "_assets", lambda: manifest)
    return bodies


def test_pinned_assets_are_kept_for_the_next_recording(assets: dict[str, bytes]) -> None:
    fetched: list[str] = []

    def request(query: httpx.Request) -> httpx.Response:
        name = Path(query.url.path).name
        fetched.append(name)
        return httpx.Response(200, content=assets[name])

    async def exercise() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            installed, concurrent = await asyncio.gather(
                models.meeting_model(http=client), models.meeting_model(http=client)
            )
            assert installed.executable.read_bytes() == b"#!/bin/sh\nexit 0\n"
            assert installed.parakeet.read_bytes() == b"parakeet"
            assert installed.diarizer.read_bytes() == b"diarizer"
            assert concurrent == installed
            assert await models.meeting_model(http=client) == installed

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
            pending = asyncio.create_task(models.meeting_model(http=client))
            await asyncio.wait_for(downloading.wait(), HANG_GUARD)
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending
            assert not (paths.meeting_models_dir() / "parakeet.gguf").exists()
            assert not list(paths.meeting_models_dir().glob("*.partial"))
            installed = await asyncio.wait_for(models.meeting_model(http=client), HANG_GUARD)
            assert installed.parakeet.read_bytes() == b"parakeet"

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
            with pytest.raises(models.MeetingModelUnavailable, match="expected size or checksum"):
                await models.meeting_model(http=client)
            assert not (paths.meeting_models_dir() / "parakeet.gguf").exists()
            assert not list(paths.meeting_models_dir().glob("*.partial"))
            broken = False
            installed = await models.meeting_model(http=client)
            assert installed.parakeet.read_bytes() == b"parakeet"

    asyncio.run(exercise())
