import asyncio
import logging
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from atlas.voice import deepgram_stt
from atlas.voice.deepgram_stt import DeepgramStt
from atlas.voice.stt import SpeechKeyRefused, SpeechToTextUnavailable
from tests.fakes.fake_deepgram import FakeDeepgram, results_frame, running
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_dials_nova_3_for_16khz_pcm16_with_the_reps_language_and_keyterms() -> None:
    async with running(FakeDeepgram()) as fake:
        stt = DeepgramStt(
            api_key="dg-key", language="en", keyterms=("Esoteria", "Acme Corp"), url=fake.url
        )
        stream = await stt.open()
        await stream.finish()

    url = urlsplit(fake.paths[0])
    assert url.path == "/v1/listen"
    assert parse_qs(url.query) == {
        "model": ["nova-3"],
        "encoding": ["linear16"],
        "sample_rate": ["16000"],
        "channels": ["1"],
        "interim_results": ["true"],
        "punctuate": ["true"],
        "smart_format": ["true"],
        "language": ["en"],
        "mip_opt_out": ["true"],
        "keyterm": ["Esoteria", "Acme Corp"],
    }
    assert fake.headers[0]["authorization"] == "Token dg-key"


async def test_audio_reaches_deepgram_in_order_and_finish_returns_the_finals() -> None:
    fake = FakeDeepgram(script=[("Hi Sarah,", True), ("following up on Tuesday.", True)])
    async with running(fake):
        stream = await DeepgramStt(api_key="k", url=fake.url).open()
        for chunk in (b"\x01\x00", b"\x02\x00", b"\x03\x00"):
            await stream.send(chunk)
        text = await stream.finish()

    assert fake.audio == [b"\x01\x00", b"\x02\x00", b"\x03\x00"]
    assert fake.controls == [{"type": "CloseStream"}]
    assert text == "Hi Sarah, following up on Tuesday."


async def test_keeps_a_trailing_interim_deepgram_never_finalised() -> None:
    fake = FakeDeepgram(script=[("Send it", True), ("by Fri", False), ("by Friday", False)])
    async with running(fake):
        stream = await DeepgramStt(api_key="k", url=fake.url).open()
        text = await stream.finish()

    assert text == "Send it by Friday"


async def test_partials_hear_the_running_text_as_it_changes() -> None:
    fake = FakeDeepgram()
    heard: list[str] = []
    got = asyncio.Event()

    async def on_partial(text: str) -> None:
        heard.append(text)
        got.set()

    async with running(fake):
        stream = await DeepgramStt(api_key="k", url=fake.url).open(on_partial)
        for transcript, is_final in [("Hi", False), ("Hi Sarah", True), ("thanks", False)]:
            got.clear()
            await fake.connections[0].send(results_frame(transcript, is_final=is_final))
            await asyncio.wait_for(got.wait(), HANG_GUARD)
        await stream.finish()

    assert heard == ["Hi", "Hi Sarah", "Hi Sarah thanks"]


async def test_finish_gives_up_on_a_stalled_deepgram_and_keeps_what_it_heard() -> None:
    fake = FakeDeepgram(hang_on_close=True)

    async with running(fake):
        stt = DeepgramStt(api_key="k", url=fake.url, finish_timeout=0.2)
        stream = await stt.open()
        await fake.connections[0].send(results_frame("Call me", is_final=True))
        text = await stream.finish()

    assert text == "Call me"


async def test_an_unreachable_deepgram_is_reported_as_unavailable() -> None:
    async with running(FakeDeepgram()) as fake:
        closed_port_url = fake.url
    stt = DeepgramStt(api_key="k", url=closed_port_url)

    with pytest.raises(SpeechToTextUnavailable):
        await stt.open()


async def test_deepgram_failing_mid_take_still_returns_what_it_heard() -> None:
    fake = FakeDeepgram(script=[("Lunch on Thursday", True)], drop_after_audio=1)
    async with running(fake):
        stream = await DeepgramStt(api_key="k", url=fake.url).open()
        await stream.send(b"\x01\x00")
        await fake.connections[0].wait_closed()
        await stream.send(b"\x02\x00")
        text = await stream.finish()

    assert text == "Lunch on Thursday"


async def test_without_an_api_key_deepgram_says_the_key_is_missing() -> None:
    with pytest.raises(SpeechKeyRefused, match="no Deepgram key"):
        await DeepgramStt(api_key="").open()


async def test_the_users_own_names_follow_the_configured_keyterms_each_once() -> None:
    async with running(FakeDeepgram()) as fake:
        stt = DeepgramStt(
            api_key="k",
            keyterms=("Esoteria", "Acme Corp"),
            vocabulary=lambda: ("Priya Shah", "acme corp", "Globex"),
            url=fake.url,
        )
        await (await stt.open()).finish()

    assert parse_qs(urlsplit(fake.paths[0]).query)["keyterm"] == [
        "Esoteria",
        "Acme Corp",
        "Priya Shah",
        "Globex",
    ]


async def test_no_more_than_deepgrams_hundred_keyterms_are_sent() -> None:
    names = tuple(f"Person {n}" for n in range(150))
    async with running(FakeDeepgram()) as fake:
        stt = DeepgramStt(api_key="k", vocabulary=lambda: names, url=fake.url)
        await (await stt.open()).finish()

    assert parse_qs(urlsplit(fake.paths[0]).query)["keyterm"] == list(names[:100])


async def test_long_names_stay_well_inside_deepgrams_500_token_limit() -> None:
    long_names = tuple(f"{n:02d}" + "x" * 39 for n in range(40))
    async with running(FakeDeepgram()) as fake:
        stt = DeepgramStt(api_key="k", vocabulary=lambda: (*long_names, "Bo"), url=fake.url)
        await (await stt.open()).finish()

    assert parse_qs(urlsplit(fake.paths[0]).query)["keyterm"] == list(long_names[:23]) + ["Bo"]


async def test_a_vocabulary_that_cannot_be_read_still_dials_with_the_configured_keyterms() -> None:
    def unreadable() -> tuple[str, ...]:
        raise OSError("rolodex-index.db is locked")

    async with running(FakeDeepgram()) as fake:
        stt = DeepgramStt(api_key="k", keyterms=("Esoteria",), vocabulary=unreadable, url=fake.url)
        await (await stt.open()).finish()

    assert parse_qs(urlsplit(fake.paths[0]).query)["keyterm"] == ["Esoteria"]


SECOND = b"\x00\x00" * 16_000


def _lines(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if "Deepgram" in record.getMessage()]


async def test_a_finished_take_leaves_one_line_with_its_audio_time_and_words(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    fake = FakeDeepgram(script=[("Hi Sarah,", True), ("following up on Tuesday.", True)])
    async with running(fake):
        stream = await DeepgramStt(api_key="k", url=fake.url).open(take_id="take-1")
        await stream.send(SECOND)
        await stream.send(SECOND[:16_000])
        await stream.finish()
        await stream.close()

    [line] = _lines(caplog)
    said = line.getMessage()
    assert line.levelno == logging.INFO
    assert "Deepgram dictation take take-1 ended" in said
    assert "1.5 s of audio sent" in said
    assert "closed 1000" in said
    assert "6 words returned" in said
    assert "Sarah" not in said


async def test_a_compose_press_says_it_was_one(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    async with running(FakeDeepgram()) as fake:
        stream = await DeepgramStt(api_key="k", url=fake.url).open(kind="compose", take_id="p-2")
        await stream.finish()

    [line] = _lines(caplog)
    assert "Deepgram compose take p-2 ended" in line.getMessage()


async def test_a_take_deepgram_drops_leaves_a_warning_with_its_close_code_and_reason(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    fake = FakeDeepgram(script=[("Lunch on Thursday", True)], drop_after_audio=1)
    async with running(fake):
        stream = await DeepgramStt(api_key="k", url=fake.url).open(take_id="take-3")
        await stream.send(SECOND)
        await fake.connections[0].wait_closed()
        await stream.send(SECOND)
        await stream.finish()

    [line] = _lines(caplog)
    said = line.getMessage()
    assert line.levelno == logging.WARNING
    assert "Deepgram dictation take take-3 failed" in said
    assert "closed 1011 (internal error)" in said
    assert "3 words returned" in said


async def test_a_take_dropped_before_it_finished_still_leaves_its_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    async with running(FakeDeepgram()) as fake:
        stream = await DeepgramStt(api_key="k", url=fake.url).open(take_id="take-4")
        await stream.send(SECOND)
        await stream.close()

    [line] = _lines(caplog)
    said = line.getMessage()
    assert line.levelno == logging.INFO
    assert "take-4" in said
    assert "1.0 s of audio sent" in said
    assert "dropped by Atlas before it finished" in said


async def test_a_take_its_caller_abandoned_leaves_its_line_when_deepgram_hangs_up(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    fake = FakeDeepgram(drop_after_audio=1)
    async with running(fake):
        sent = asyncio.Event()

        async def caller() -> None:
            stream = await DeepgramStt(api_key="k", url=fake.url).open(take_id="take-5")
            await stream.send(SECOND)
            sent.set()
            await asyncio.Event().wait()

        listening = asyncio.create_task(caller())
        await sent.wait()
        await fake.connections[0].wait_closed()
        listening.cancel()
        deadline = time.monotonic() + HANG_GUARD
        while not _lines(caplog):
            assert time.monotonic() < deadline
            await asyncio.sleep(0.05)

    [line] = _lines(caplog)
    assert line.levelno == logging.WARNING
    assert "take-5" in line.getMessage()
    assert "closed 1011" in line.getMessage()


async def test_a_take_deepgram_never_opened_leaves_a_warning_naming_the_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    async with running(FakeDeepgram()) as fake:
        closed_port_url = fake.url

    with pytest.raises(SpeechToTextUnavailable):
        await DeepgramStt(api_key="k", url=closed_port_url).open(take_id="take-7")

    [line] = _lines(caplog)
    assert line.levelno == logging.WARNING
    assert "Deepgram dictation take take-7 failed" in line.getMessage()
    assert "closed error ConnectionRefusedError" in line.getMessage()


async def test_a_stalled_deepgram_leaves_a_warning_that_it_stalled(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    async with running(FakeDeepgram(hang_on_close=True)) as fake:
        stt = DeepgramStt(api_key="k", url=fake.url, finish_timeout=0.2)
        stream = await stt.open(take_id="take-6")
        await stream.finish()

    [line] = _lines(caplog)
    assert line.levelno == logging.WARNING
    assert "stalled" in line.getMessage()


async def test_a_take_dropped_while_connecting_leaves_one_info_line_saying_so(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    looking = threading.Event()
    let_go = threading.Event()

    def slow_names() -> tuple[str, ...]:
        looking.set()
        let_go.wait()
        return ()

    async with running(FakeDeepgram()) as fake:
        stt = DeepgramStt(api_key="k", vocabulary=slow_names, url=fake.url)
        opening = asyncio.create_task(stt.open(take_id="take-8"))
        await asyncio.to_thread(looking.wait)
        opening.cancel()
        try:
            with pytest.raises(asyncio.CancelledError):
                await opening
        finally:
            let_go.set()

    [line] = _lines(caplog)
    assert line.levelno == logging.INFO
    assert "Deepgram dictation take take-8 ended" in line.getMessage()
    assert "closed cancelled while connecting" in line.getMessage()


async def test_a_take_whose_users_names_fail_unexpectedly_leaves_one_warning_naming_why(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    def broken() -> tuple[str, ...]:
        raise RuntimeError("the index broke")

    async with running(FakeDeepgram()) as fake:
        stt = DeepgramStt(api_key="k", vocabulary=broken, url=fake.url)
        with pytest.raises(RuntimeError):
            await stt.open(take_id="take-9")

    [line] = _lines(caplog)
    assert line.levelno == logging.WARNING
    assert "Deepgram dictation take take-9 failed" in line.getMessage()
    assert "closed error RuntimeError" in line.getMessage()


async def test_a_take_whose_dial_fails_unexpectedly_leaves_one_warning_naming_why(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    caplog.set_level(logging.INFO)

    async def refused(*_: object, **__: object) -> object:
        raise LookupError("no codec for the handshake")

    monkeypatch.setattr(deepgram_stt, "connect", refused)

    with pytest.raises(LookupError):
        await DeepgramStt(api_key="k").open(take_id="take-10")

    [line] = _lines(caplog)
    assert line.levelno == logging.WARNING
    assert "Deepgram dictation take take-10 failed" in line.getMessage()
    assert "closed error LookupError" in line.getMessage()


async def test_a_take_with_no_key_leaves_one_warning_saying_so(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    with pytest.raises(SpeechToTextUnavailable):
        await DeepgramStt(api_key="").open(take_id="take-11")

    [line] = _lines(caplog)
    assert line.levelno == logging.WARNING
    assert "take-11 failed" in line.getMessage()
    assert "closed There is no Deepgram key" in line.getMessage()


async def test_defaults_to_english_and_uses_multi_when_auto_is_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-key")
    async with running(FakeDeepgram()) as fake:
        stt = deepgram_stt.from_config()
        stt = DeepgramStt(
            api_key="dg-key",
            model=stt._model,  # pyright: ignore[reportPrivateUsage] - checks from_config defaults
            language=stt._language,  # pyright: ignore[reportPrivateUsage] - checks from_config defaults
            url=fake.url,
        )
        stream = await stt.open()
        await stream.finish()

        (tmp_path / "config.yaml").write_text("voice:\n  language: auto\n")
        auto_stt = deepgram_stt.from_config()
        auto_stt = DeepgramStt(
            api_key="dg-key",
            model=auto_stt._model,  # pyright: ignore[reportPrivateUsage] - checks explicit auto
            language=auto_stt._language,  # pyright: ignore[reportPrivateUsage] - checks explicit auto
            url=fake.url,
        )
        stream = await auto_stt.open()
        await stream.finish()

    assert parse_qs(urlsplit(fake.paths[0]).query)["language"] == ["en"]
    assert parse_qs(urlsplit(fake.paths[1]).query)["language"] == ["multi"]
