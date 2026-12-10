"""A cloud service the user brought a key to hears their takes as they speak and a recording they
send in chat part by part, with the key saved in Settings; a refused or missing key says so
instead of hearing nothing."""

import asyncio
import io
import logging
import wave
from collections.abc import AsyncIterator

import av
import httpx
import pytest

from atlas import provider_keys
from atlas.integrations.deepgram import ListenFailed
from atlas.speech_models import GROQ_WHISPER, CloudModel
from atlas.voice import cloud_speech
from atlas.voice.cloud_stt import CloudFiles, CloudStt
from atlas.voice.stt import SpeechKeyRefused
from tests.voice.audio import voice
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio

A_SECOND = 32_000


class Groq:
    """Groq as the adapter would answer: each stretch's length in whole seconds, as words."""

    def __init__(self, *, refuses: bool = False) -> None:
        self.refuses = refuses
        self.heard: list[float] = []
        self.sent_bytes: list[int] = []

    async def __call__(
        self, model: CloudModel, key: str, wav: bytes, *, language: str | None = None
    ) -> str:
        assert model == GROQ_WHISPER and key == "gsk_the-users-key"
        if self.refuses:
            raise SpeechKeyRefused("Groq refused the key.")
        self.sent_bytes.append(len(wav))
        with av.open(io.BytesIO(wav), mode="r") as container:
            stream = container.streams.audio[0]
            samples = sum(frame.samples for frame in container.decode(audio=0))
            seconds = samples / stream.rate
        self.heard.append(seconds)
        return " ".join(["word"] * round(seconds))


@pytest.fixture
def groq_key() -> None:
    provider_keys.save("GROQ_API_KEY", "gsk_the-users-key")


async def test_a_take_is_heard_by_the_service_and_its_line_says_the_audio_was_sent(
    groq_key: None, caplog: pytest.LogCaptureFixture
) -> None:
    first_words = asyncio.Event()
    partials: list[str] = []

    async def partial(text: str) -> None:
        partials.append(text)
        first_words.set()

    stream = await CloudStt(GROQ_WHISPER, Groq()).open(partial, take_id="t-1")
    spoken = voice(1, 3.0).tobytes()
    await stream.send(spoken[:A_SECOND])
    await asyncio.wait_for(first_words.wait(), HANG_GUARD)
    await stream.send(spoken[A_SECOND:])
    with caplog.at_level(logging.INFO):
        text = await stream.finish()

    assert partials == ["word"]
    assert text == "word word word"
    assert "Groq dictation take t-1 ended: 3.0 s of audio sent" in caplog.text


async def test_a_take_with_no_key_or_a_refused_one_says_the_key_is_the_trouble() -> None:
    with pytest.raises(SpeechKeyRefused, match="no Groq key"):
        await CloudStt(GROQ_WHISPER, Groq()).open()

    provider_keys.save("GROQ_API_KEY", "gsk_the-users-key")
    stream = await CloudStt(GROQ_WHISPER, Groq(refuses=True)).open()
    await stream.send(voice(1, 0.5).tobytes())
    with pytest.raises(SpeechKeyRefused, match="Groq refused the key"):
        await stream.finish()


async def _sent(seconds: float) -> AsyncIterator[bytes]:
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
        audio.writeframes(voice(2, seconds).tobytes())
    yield output.getvalue()


async def test_a_sent_recording_is_heard_in_parts_cut_at_pauses_as_one_voice(
    groq_key: None,
) -> None:
    groq = Groq()

    transcript = await CloudFiles(GROQ_WHISPER, groq).transcribe(
        _sent(65.0), "audio/wav", about="f-1"
    )

    assert len(groq.heard) == 3 and 64.5 < sum(groq.heard) < 65.5
    assert all(26 <= seconds <= 30 for seconds in groq.heard[:2])
    assert sum(groq.sent_bytes) < 65 * A_SECOND * 0.35
    assert {turn.speaker for turn in transcript.turns} == {"Speaker 1"}
    assert sum(len(turn.text.split()) for turn in transcript.turns) == sum(
        round(seconds) for seconds in groq.heard
    )
    assert transcript.turns[0].at_sec == 0.0
    assert 64 < transcript.seconds < 66


async def test_a_sent_recording_with_a_refused_key_tells_the_model_where_to_fix_it(
    groq_key: None,
) -> None:
    with pytest.raises(ListenFailed, match="Groq key was refused.*Settings › Speech"):
        await CloudFiles(GROQ_WHISPER, Groq(refuses=True)).transcribe(_sent(2.0), "audio/wav")


async def test_cloud_files_reuses_one_http_client_across_all_parts(
    groq_key: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen_clients: list[int] = []
    seen_media_types: list[str | None] = []

    async def fake_hear(
        model: CloudModel,
        key: str,
        audio: bytes,
        *,
        language: str | None = None,
        media_type: str | None = None,
        http: httpx.AsyncClient | None = None,
    ) -> str:
        assert http is not None
        seen_clients.append(id(http))
        seen_media_types.append(media_type)
        return "hello"

    monkeypatch.setattr(cloud_speech, "hear", fake_hear)

    transcript = await CloudFiles(GROQ_WHISPER).transcribe(_sent(65.0), "audio/wav", about="f-2")

    assert len(seen_clients) == 3
    assert len(set(seen_clients)) == 1
    assert seen_media_types == [cloud_speech.MP3] * 3
    assert transcript.turns
