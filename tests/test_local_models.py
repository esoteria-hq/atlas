"""Local speech models install once, are shared by every feature, and a failed download can be
retried."""

import asyncio
import hashlib
import io
import tarfile
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import httpx
import pytest

from atlas import local_models, paths, speech_models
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


def _keep_trying(
    models: local_models.LocalModels, until: float, pressed: tuple[float, ...] = ()
) -> None:
    async def exercise() -> None:
        for second in range(0, int(until) + 1, 5):
            if second in pressed:
                models.want(PARAKEET, float(second))
            await models.keep_ready(PARAKEET, desktop_on_line=True, now=float(second))

    asyncio.run(exercise())


def _network_answering(
    monkeypatch: pytest.MonkeyPatch,
    assets: dict[str, bytes],
    tried: list[httpx.Request],
    answer: httpx.Response,
) -> None:
    """The runtime as pinned, and `answer` for the model, each try of it kept in `tried`."""

    def request(query: httpx.Request) -> httpx.Response:
        name = Path(query.url.path).name
        if name != "parakeet.gguf":
            return httpx.Response(200, content=assets[name])
        tried.append(query)
        return answer

    monkeypatch.setattr(
        local_models, "_network", lambda: httpx.AsyncClient(transport=httpx.MockTransport(request))
    )


def test_a_download_that_keeps_failing_waits_twice_as_long_each_time_up_to_an_hour(
    assets: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [0.0]
    tried: list[float] = []

    def request(query: httpx.Request) -> httpx.Response:
        tried.append(clock[0])
        return httpx.Response(503)

    monkeypatch.setattr(
        local_models, "_network", lambda: httpx.AsyncClient(transport=httpx.MockTransport(request))
    )
    models = local_models.LocalModels()

    async def exercise() -> None:
        for second in range(0, 4 * 3600, 5):
            clock[0] = float(second)
            await models.keep_ready(PARAKEET, desktop_on_line=True, now=clock[0])

    asyncio.run(exercise())
    waits = [later - earlier for earlier, later in zip(tried, tried[1:], strict=False)]
    assert waits[:5] == [30.0, 60.0, 120.0, 240.0, 480.0]
    assert max(waits) == 3600.0


def test_a_download_that_arrives_wrong_waits_an_hour(
    assets: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    tried: list[httpx.Request] = []
    _network_answering(monkeypatch, assets, tried, httpx.Response(200, content=b"parakeeT"))
    models = local_models.LocalModels()

    _keep_trying(models, until=3595)
    assert len(tried) == 1
    _keep_trying(models, until=3600)
    assert len(tried) == 2


def test_a_press_starts_a_try_once_30_s_have_passed_since_the_last(
    assets: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    tried: list[httpx.Request] = []
    _network_answering(monkeypatch, assets, tried, httpx.Response(503))
    models = local_models.LocalModels()

    _keep_trying(models, until=70, pressed=(10, 65))

    assert len(tried) == 3
    assert models.want(PARAKEET, 70.0) is False


def test_a_cut_download_goes_on_from_where_it_stopped(assets: dict[str, bytes]) -> None:
    body = assets["parakeet.gguf"]
    asked: list[str | None] = []

    class Cut(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield body[:3]
            raise httpx.ReadError("the network went away")

    def request(query: httpx.Request) -> httpx.Response:
        name = Path(query.url.path).name
        if name != "parakeet.gguf":
            return httpx.Response(200, content=assets[name])
        asked.append(query.headers.get("range"))
        if query.headers.get("range") == "bytes=3-":
            return httpx.Response(
                206, content=body[3:], headers={"content-range": f"bytes 3-7/{len(body)}"}
            )
        return httpx.Response(200, stream=Cut())

    async def exercise() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            with pytest.raises(local_models.LocalModelsUnavailable):
                await local_models.install(PARAKEET, http=client)
            await local_models.install(PARAKEET, http=client)

    asyncio.run(exercise())
    assert asked == [None, "bytes=3-"]
    assert (paths.local_models_dir() / "parakeet.gguf").read_bytes() == body


def _cut_then_ranged(
    assets: dict[str, bytes], asked: list[str | None]
) -> Callable[[httpx.Request], httpx.Response]:
    """The host: Parakeet's first download cut after 3 bytes, then the rest when asked by range."""
    body = assets["parakeet.gguf"]

    class Cut(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield body[:3]
            raise httpx.ReadError("the network went away")

    def request(query: httpx.Request) -> httpx.Response:
        name = Path(query.url.path).name
        if name != "parakeet.gguf":
            return httpx.Response(200, content=assets[name])
        asked.append(query.headers.get("range"))
        if query.headers.get("range") == "bytes=3-":
            return httpx.Response(
                206, content=body[3:], headers={"content-range": f"bytes 3-7/{len(body)}"}
            )
        return httpx.Response(200, stream=Cut())

    return request


def test_the_background_download_goes_on_from_a_cut_after_the_speaker_labels_install(
    assets: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str | None] = []
    request = _cut_then_ranged(assets, asked)
    monkeypatch.setattr(
        local_models, "_network", lambda: httpx.AsyncClient(transport=httpx.MockTransport(request))
    )
    monkeypatch.setattr(speech_models, "LOCAL_MODELS", (PARAKEET, DIARIZER))
    models = local_models.LocalModels()

    async def exercise() -> None:
        for now in (0.0, 30.0):
            for model in (PARAKEET, DIARIZER):
                await models.keep_ready(model, desktop_on_line=True, now=now)

    asyncio.run(exercise())
    assert asked == [None, "bytes=3-"]
    assert (paths.local_models_dir() / "parakeet.gguf").read_bytes() == assets["parakeet.gguf"]


def test_a_partial_the_host_wont_go_on_from_is_dropped_and_fetched_whole(
    assets: dict[str, bytes],
) -> None:
    asked: list[str | None] = []
    paths.local_models_dir().mkdir(parents=True, exist_ok=True)
    (paths.local_models_dir() / "parakeet.gguf.partial").write_bytes(b"par")

    def request(query: httpx.Request) -> httpx.Response:
        name = Path(query.url.path).name
        if name != "parakeet.gguf":
            return httpx.Response(200, content=assets[name])
        asked.append(query.headers.get("range"))
        if query.headers.get("range"):
            return httpx.Response(416)
        return httpx.Response(200, content=assets[name])

    async def exercise() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            await local_models.install(PARAKEET, http=client)

    asyncio.run(exercise())
    assert asked == ["bytes=3-", None]
    assert (paths.local_models_dir() / "parakeet.gguf").read_bytes() == assets["parakeet.gguf"]


def test_a_resumed_copy_that_comes_out_wrong_is_fetched_whole_at_once(
    assets: dict[str, bytes],
) -> None:
    asked: list[str | None] = []
    paths.local_models_dir().mkdir(parents=True, exist_ok=True)
    (paths.local_models_dir() / "parakeet.gguf.partial").write_bytes(b"XYZ")
    body = assets["parakeet.gguf"]

    def request(query: httpx.Request) -> httpx.Response:
        name = Path(query.url.path).name
        if name != "parakeet.gguf":
            return httpx.Response(200, content=assets[name])
        asked.append(query.headers.get("range"))
        if query.headers.get("range") == "bytes=3-":
            return httpx.Response(
                206, content=body[3:], headers={"content-range": f"bytes 3-7/{len(body)}"}
            )
        return httpx.Response(200, content=body)

    async def exercise() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            await local_models.install(PARAKEET, http=client)

    asyncio.run(exercise())
    assert asked == ["bytes=3-", None]
    assert (paths.local_models_dir() / "parakeet.gguf").read_bytes() == body


def test_after_a_copy_that_came_out_wrong_a_press_skips_the_hours_wait_once(
    assets: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each wrong copy is a whole download (714 MB for Parakeet): presses mustn't chain them."""
    tried: list[httpx.Request] = []
    _network_answering(monkeypatch, assets, tried, httpx.Response(200, content=b"parakeeT"))
    models = local_models.LocalModels()

    _keep_trying(models, until=600, pressed=(60, 120, 300))

    assert len(tried) == 2
    assert models.want(PARAKEET, 600.0) is False
    assert models.broken(PARAKEET, 600.0)


@pytest.mark.parametrize("busy", [408, 429])
def test_a_host_that_says_to_come_back_later_keeps_the_partial_file(
    assets: dict[str, bytes], busy: int
) -> None:
    asked: list[str | None] = []
    paths.local_models_dir().mkdir(parents=True, exist_ok=True)
    partial = paths.local_models_dir() / "parakeet.gguf.partial"
    partial.write_bytes(b"par")
    body = assets["parakeet.gguf"]

    def request(query: httpx.Request) -> httpx.Response:
        name = Path(query.url.path).name
        if name != "parakeet.gguf":
            return httpx.Response(200, content=assets[name])
        asked.append(query.headers.get("range"))
        if len(asked) == 1:
            return httpx.Response(busy)
        return httpx.Response(
            206, content=body[3:], headers={"content-range": f"bytes 3-7/{len(body)}"}
        )

    async def install() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            await local_models.install(PARAKEET, http=client)

    with pytest.raises(local_models.LocalModelsUnavailable):
        asyncio.run(install())
    assert partial.read_bytes() == b"par"
    asyncio.run(install())

    assert asked == ["bytes=3-", "bytes=3-"]
    assert (paths.local_models_dir() / "parakeet.gguf").read_bytes() == body


def test_a_download_the_user_starts_says_how_far_it_has_got_and_ends_installed(
    assets: dict[str, bytes],
) -> None:
    models = local_models.LocalModels()
    seen: list[tuple[int, int] | None] = []
    reached, release = asyncio.Event(), asyncio.Event()

    async def request(query: httpx.Request) -> httpx.Response:
        if Path(query.url.path).name == "parakeet.gguf":
            seen.append(models.progress(PARAKEET))
            reached.set()
            await release.wait()
        return httpx.Response(200, content=assets[Path(query.url.path).name])

    async def exercise() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            models.start(PARAKEET, http=client)
            models.start(PARAKEET, http=client)
            assert models.state(PARAKEET) == "downloading"
            await asyncio.wait_for(reached.wait(), HANG_GUARD)
            release.set()
            await asyncio.wait_for(models.downloaded(PARAKEET), HANG_GUARD)
            assert models.state(PARAKEET) == "installed"
            assert models.progress(PARAKEET) is None

    asyncio.run(exercise())
    runtime = len(assets["runtime.tar.gz"])
    assert seen == [(runtime, runtime + len(b"parakeet"))]


def test_a_cancelled_download_leaves_nothing_and_waits_until_someone_asks_again(
    assets: dict[str, bytes],
) -> None:
    models = local_models.LocalModels()
    asked = 0
    reached = asyncio.Event()

    async def request(query: httpx.Request) -> httpx.Response:
        nonlocal asked
        if Path(query.url.path).name == "parakeet.gguf":
            asked += 1
            if asked == 1:
                reached.set()
                await asyncio.Event().wait()
        return httpx.Response(200, content=assets[Path(query.url.path).name])

    async def exercise() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            models.start(PARAKEET, http=client)
            await asyncio.wait_for(reached.wait(), HANG_GUARD)
            await models.cancel(PARAKEET)
            assert models.state(PARAKEET) == "missing"
            assert not list(paths.local_models_dir().glob("*.partial"))
            await models.keep_ready(PARAKEET, desktop_on_line=True, now=0.0, http=client)
            assert asked == 1
            models.want(PARAKEET)
            await models.keep_ready(PARAKEET, desktop_on_line=True, now=0.0, http=client)
            assert models.state(PARAKEET) == "installed"

    asyncio.run(exercise())


def test_deleting_a_model_frees_its_file_and_leaves_the_others(assets: dict[str, bytes]) -> None:
    def request(query: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=assets[Path(query.url.path).name])

    async def exercise() -> None:
        models = local_models.LocalModels()
        async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as client:
            await models.fetch(PARAKEET, DIARIZER, http=client)
            await models.delete(PARAKEET)
            await models.delete(PARAKEET)
        assert models.state(PARAKEET) == "missing"
        assert models.state(DIARIZER) == "installed"

    asyncio.run(exercise())
