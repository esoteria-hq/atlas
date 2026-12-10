"""A recording the user sent, heard by Deepgram's batch Listen API: who said what and when."""

import logging
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest

from atlas.integrations.deepgram import Deepgram, ListenFailed, Transcript, Turn

type Json = dict[str, Any]


def said(at: float, text: str, speaker: int) -> Json:
    return {
        "word": text.strip(".,?!").lower(),
        "punctuated_word": text,
        "start": at,
        "end": at + 0.4,
        "speaker": speaker,
    }


def heard(words: list[Json], seconds: float = 95.2) -> Json:
    return {
        "metadata": {"duration": seconds, "channels": 1},
        "results": {
            "channels": [
                {"alternatives": [{"transcript": "…", "words": words}], "detected_language": "en"}
            ]
        },
    }


async def chunks(*parts: bytes) -> AsyncIterator[bytes]:
    for part in parts:
        yield part


async def transcribe(
    answer: Callable[[httpx.Request], httpx.Response], media_type: str = "audio/ogg"
) -> Transcript:
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        return await Deepgram("dg-key", http=http).transcribe(
            chunks(b"OggS", b" audio"), media_type
        )


@pytest.mark.anyio
async def test_one_file_is_sent_whole_as_one_channel_of_its_own_media_type() -> None:
    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json=heard([]))

    await transcribe(answer, "audio/ogg")

    (request,) = sent
    assert request.method == "POST"
    assert str(request.url.copy_with(query=None)) == "https://api.deepgram.com/v1/listen"
    assert dict(request.url.params) == {
        "model": "nova-3",
        "diarize": "true",
        "smart_format": "true",
        "punctuate": "true",
        "detect_language": "true",
        "mip_opt_out": "true",
    }
    assert request.headers["Content-Type"] == "audio/ogg"
    assert request.headers["Authorization"] == "Token dg-key"
    assert request.content == b"OggS audio"


@pytest.mark.anyio
async def test_each_voice_is_a_speaker_numbered_as_they_first_speak() -> None:
    words = [
        said(1.2, "Thanks", 1),
        said(1.6, "for", 1),
        said(2.0, "joining.", 1),
        said(3.5, "Happy", 0),
        said(3.9, "to.", 0),
        said(83.0, "Pricing?", 1),
    ]

    transcript = await transcribe(lambda _: httpx.Response(200, json=heard(words)))

    assert transcript == Transcript(
        (
            Turn(1.2, "Speaker 1", "Thanks for joining."),
            Turn(3.5, "Speaker 2", "Happy to."),
            Turn(83.0, "Speaker 1", "Pricing?"),
        ),
        seconds=95.2,
    )
    assert transcript.speakers == 2


@pytest.mark.anyio
async def test_a_long_turn_breaks_at_a_sentence_once_it_has_run_half_a_minute() -> None:
    words = [
        said(0.0, "Our", 0),
        said(10.0, "renewal", 0),
        said(20.0, "is", 0),
        said(29.0, "early.", 0),
        said(31.0, "Budget", 0),
        said(35.0, "closed.", 0),
        said(36.0, "We", 0),
        said(40.0, "wait.", 0),
    ]

    transcript = await transcribe(lambda _: httpx.Response(200, json=heard(words)))

    assert transcript.turns == (
        Turn(0.0, "Speaker 1", "Our renewal is early. Budget closed."),
        Turn(36.0, "Speaker 1", "We wait."),
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "words"),
    [
        (401, "Atlas's transcription refused its key"),
        (400, "Atlas couldn't hear this file's audio"),
        (429, "Atlas's transcription is busy"),
        (503, "Atlas's transcription didn't answer"),
    ],
)
async def test_a_refusal_says_why_in_words(status: int, words: str) -> None:
    def answer(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"err_msg": "no"})

    with pytest.raises(ListenFailed, match=words):
        await transcribe(answer)


@pytest.mark.anyio
async def test_no_answer_at_all_says_so() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    with pytest.raises(ListenFailed, match="Atlas's transcription didn't answer"):
        await transcribe(answer)


def _deepgram_lines(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if "Deepgram" in record.getMessage()]


@pytest.mark.anyio
async def test_a_file_heard_leaves_one_line_with_its_length_and_words(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    words = [said(0.5, "Morning,", 0), said(1.0, "Dana.", 0), said(2.0, "Hi!", 1)]

    await transcribe(lambda _: httpx.Response(200, json=heard(words, seconds=95.2)))

    [line] = _deepgram_lines(caplog)
    message = line.getMessage()
    assert line.levelno == logging.INFO
    assert "Deepgram file ended" in message
    assert "95.2 s of audio sent (10 bytes)" in message
    assert "closed HTTP 200" in message
    assert "3 words returned" in message
    assert "Dana" not in message


@pytest.mark.anyio
async def test_a_refused_file_leaves_a_warning_with_deepgrams_status_and_reason(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    refusal = {"err_code": "TOO_MANY_REQUESTS", "err_msg": "Too many requests."}

    with pytest.raises(ListenFailed):
        await transcribe(lambda _: httpx.Response(429, json=refusal))

    [line] = _deepgram_lines(caplog)
    assert line.levelno == logging.WARNING
    assert "closed HTTP 429 (Too many requests.)" in line.getMessage()


@pytest.mark.anyio
async def test_no_answer_at_all_leaves_a_warning_naming_the_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    def answer(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    with pytest.raises(ListenFailed):
        await transcribe(answer)

    [line] = _deepgram_lines(caplog)
    assert line.levelno == logging.WARNING
    assert "error ConnectError" in line.getMessage()


@pytest.mark.anyio
async def test_audio_that_cannot_be_read_while_sending_leaves_a_warning_naming_the_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    async def unreadable() -> AsyncIterator[bytes]:
        yield b"OggS"
        raise OSError("the recording's disk went away")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=heard([])))
    ) as http:
        with pytest.raises(OSError, match="disk went away"):
            await Deepgram("dg-key", http=http).transcribe(unreadable(), "audio/ogg")

    [line] = _deepgram_lines(caplog)
    assert line.levelno == logging.WARNING
    assert "closed error OSError" in line.getMessage()
    assert "cancelled" not in line.getMessage()


@pytest.mark.anyio
async def test_a_file_the_user_sent_is_named_in_its_line_by_its_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=heard([])))
    ) as http:
        await Deepgram("dg-key", http=http).transcribe(
            chunks(b"OggS"), "audio/ogg", about="file-4f2a"
        )

    [line] = _deepgram_lines(caplog)
    assert "Deepgram file file-4f2a ended" in line.getMessage()


@pytest.mark.anyio
async def test_deepgram_reuses_provided_http_client_without_allocating_another(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=heard([])))
    ) as http:

        def forbid(*_args: object, **_kwargs: object) -> httpx.AsyncClient:
            raise AssertionError("httpx.AsyncClient should not be created when http is provided")

        monkeypatch.setattr(httpx, "AsyncClient", forbid)
        await Deepgram("dg-key", http=http).transcribe(chunks(b"OggS"), "audio/ogg")
