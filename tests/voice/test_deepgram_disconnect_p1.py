"""D6 regression: Deepgram abnormal drop or stall with no transcript raises unavailable."""

from __future__ import annotations

import pytest

from atlas.voice.deepgram_stt import DeepgramStt
from atlas.voice.stt import SpeechToTextUnavailable
from tests.fakes.fake_deepgram import FakeDeepgram, running

pytestmark = pytest.mark.anyio

SECOND = b"\x00\x00" * 16_000


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_deepgram_dropping_with_no_transcript_raises_unavailable() -> None:
    fake = FakeDeepgram(script=[], drop_after_audio=1)
    async with running(fake):
        stream = await DeepgramStt(api_key="k", url=fake.url).open(take_id="drop-empty")
        await stream.send(SECOND)
        await fake.connections[0].wait_closed()
        await stream.send(SECOND)
        with pytest.raises(SpeechToTextUnavailable):
            await stream.finish()


async def test_deepgram_stalling_after_audio_with_no_transcript_raises_unavailable() -> None:
    fake = FakeDeepgram(hang_on_close=True)
    async with running(fake):
        stream = await DeepgramStt(api_key="k", url=fake.url, finish_timeout=0.2).open(
            take_id="stall-empty"
        )
        await stream.send(SECOND)
        with pytest.raises(SpeechToTextUnavailable):
            await stream.finish()
