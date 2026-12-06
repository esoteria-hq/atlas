"""A recording or video the user sends in chat, heard on this computer by the speech model they
chose: whatever audio or video kind chat takes, cut into the meetings' windows, its words timed,
its voices told apart, and one line in the log."""

import io
import logging
import sys
import wave
from collections.abc import AsyncIterator

import numpy as np
import pytest

from atlas import local_models
from atlas.integrations.deepgram import ListenFailed, Transcript, Turn
from atlas.local_models import LocalModels
from atlas.speech_models import PARAKEET_V3, SPEAKER_LABELS
from atlas.store import message_files
from atlas.voice.local_meeting_stt import ParakeetFiles
from tests.fakes import fake_speech_runtime
from tests.fakes.fake_speech_runtime import recording, tone

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(sys.platform == "win32", reason="Atlas pins no speech runtime for Windows"),
]

# How each kind chat takes is written to make one: a container, its sound's codec and rate, and a
# picture codec for a video.
WRITTEN = {
    ".mp3": ("mp3", "mp3", 44_100, None),
    ".m4a": ("ipod", "aac", 48_000, None),
    ".wav": ("wav", "pcm_s16le", 44_100, None),
    ".aac": ("adts", "aac", 48_000, None),
    ".ogg": ("ogg", "libopus", 48_000, None),
    ".oga": ("ogg", "flac", 44_100, None),
    ".opus": ("opus", "libopus", 48_000, None),
    ".flac": ("flac", "flac", 44_100, None),
    ".webm": ("webm", "libopus", 48_000, None),
    ".mp4": ("mp4", "aac", 48_000, "mpeg4"),
    ".m4v": ("mp4", "aac", 48_000, "mpeg4"),
    ".mov": ("mov", "aac", 48_000, "mpeg4"),
    ".mkv": ("matroska", "aac", 48_000, "mpeg4"),
    ".avi": ("avi", "mp3", 44_100, "mpeg4"),
    ".wmv": ("asf", "wmav2", 44_100, "wmv2"),
    ".flv": ("flv", "mp3", 44_100, "flv"),
}


@pytest.fixture
def speech_on_disk() -> None:
    """The runtime and both models where the installer leaves them, each model's weights a sparse
    file of its pinned size."""
    place = local_models.location()
    fake_speech_runtime.install(place.executable)
    for model in (PARAKEET_V3, SPEAKER_LABELS):
        with place.weights(model).open("wb") as weights:
            weights.truncate(model.weights.size)


async def sent(content: bytes) -> AsyncIterator[bytes]:
    for start in range(0, len(content), 1024 * 1024):
        yield content[start : start + 1024 * 1024]


def wav(seconds: float, loud: list[tuple[float, float]]) -> bytes:
    written = io.BytesIO()
    samples = (tone(seconds, 16_000, loud) * 32767).astype(np.int16)
    with wave.open(written, "wb") as audio:
        audio.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
        audio.writeframes(samples.tobytes())
    return written.getvalue()


async def test_a_long_call_is_heard_turn_by_turn_with_who_spoke_and_when(
    speech_on_disk: None, caplog: pytest.LogCaptureFixture
) -> None:
    # Sound in its 2nd second and its 92nd, which falls in the second 90 s window.
    call = wav(95, [(1, 2), (91, 92)])

    with caplog.at_level(logging.INFO, logger="atlas.listened"):
        heard = await ParakeetFiles(PARAKEET_V3).transcribe(sent(call), "audio/wav", about="f-1")

    # The fake hears the word of the second's place in its window: 1 in the first, 3 in the next.
    assert heard == Transcript(
        (Turn(1.1, "Speaker 1", "Sarah,"), Turn(91.1, "Speaker 2", "pilot")), seconds=95.0
    )
    [line] = [record.getMessage() for record in caplog.records]
    assert line.startswith(
        "Parakeet file f-1 ended: 95.0 s of audio heard on this computer "
        f"({len(call)} bytes), open "
    )
    assert line.endswith(", closed finished after 2 windows, 2 words returned")


@pytest.mark.parametrize(
    "ending",
    [
        ending
        for kind in message_files.KINDS
        if kind.word in ("Audio", "Video")
        for ending in kind.endings
    ],
)
async def test_every_audio_and_video_kind_chat_takes_is_heard(
    speech_on_disk: None, ending: str
) -> None:
    container, codec, rate, picture = WRITTEN[ending]
    # Half a second more than three whole seconds: Windows Media's encoder shortens the end.
    clip = tone(3.5, rate, [(0, 3.5)])
    sent_file = recording(container, clip, codec=codec, rate=rate, video=picture)

    heard = await ParakeetFiles(PARAKEET_V3).transcribe(
        sent(sent_file), message_files.media_type_of(f"clip{ending}", ""), about="f-1"
    )

    assert heard.turns == (Turn(0.1, "Speaker 1", "Hi Sarah, the"),)
    assert heard.seconds == pytest.approx(3.5, abs=0.1)


async def test_a_video_with_no_sound_says_so(speech_on_disk: None) -> None:
    silent_film = recording("mp4", None, video="mpeg4", pictures=3.0)

    with pytest.raises(ListenFailed, match="no sound"):
        await ParakeetFiles(PARAKEET_V3).transcribe(sent(silent_film), "video/mp4", about="f-1")


async def test_a_file_that_isnt_a_recording_says_so(speech_on_disk: None) -> None:
    with pytest.raises(ListenFailed, match="couldn't hear this file's audio"):
        await ParakeetFiles(PARAKEET_V3).transcribe(
            sent(b"ID3 not really audio"), "audio/mpeg", about="f-1"
        )


async def test_before_the_model_is_here_it_says_to_try_again_soon() -> None:
    models = LocalModels()

    with pytest.raises(ListenFailed, match="still downloading"):
        await ParakeetFiles(PARAKEET_V3, models).transcribe(
            sent(wav(2, [(0, 2)])), "audio/wav", about="f-1"
        )
