"""Local meeting transcription across the audio and native process boundary."""

import sys
import wave
from pathlib import Path

import pytest

from atlas import paths
from atlas.config_voice import meeting_speech_model, speech_model
from atlas.local_models import Installed, LocalModels
from atlas.speech_models import (
    DEEPGRAM_NOVA_3,
    NEMOTRON_MULTILINGUAL,
    PARAKEET_V3,
    LocalModel,
    Pinned,
)
from atlas.voice.chosen_speech import ChosenMeetings
from atlas.voice.local_meeting_stt import ParakeetMeetings
from atlas.voice.meeting_stt import DeepgramMeetings


def test_with_no_choice_a_deepgram_key_keeps_dictation_on_deepgram_and_meetings_stay_here(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    assert (speech_model(), meeting_speech_model()) == (
        NEMOTRON_MULTILINGUAL,
        NEMOTRON_MULTILINGUAL,
    )

    monkeypatch.setenv("DEEPGRAM_API_KEY", "configured-voice-key")
    assert (speech_model(), meeting_speech_model()) == (DEEPGRAM_NOVA_3, NEMOTRON_MULTILINGUAL)
    assert isinstance(ChosenMeetings(LocalModels()).transcriber(), ParakeetMeetings)

    paths.config_file().write_text("voice:\n  meeting_transcription: local\n")
    assert (speech_model(), meeting_speech_model()) == (DEEPGRAM_NOVA_3, NEMOTRON_MULTILINGUAL)

    paths.config_file().write_text("voice:\n  meeting_transcription: deepgram\n")
    assert (speech_model(), meeting_speech_model()) == (DEEPGRAM_NOVA_3, DEEPGRAM_NOVA_3)
    assert isinstance(ChosenMeetings(LocalModels()).transcriber(), DeepgramMeetings)

    paths.config_file().write_text("voice:\n  speech_model: parakeet-tdt-0.6b-v3\n")
    assert (speech_model(), meeting_speech_model()) == (PARAKEET_V3, PARAKEET_V3)

    monkeypatch.delenv("DEEPGRAM_API_KEY")
    paths.config_file().write_text("voice:\n  speech_model: deepgram-nova-3\n")
    assert (speech_model(), meeting_speech_model()) == (DEEPGRAM_NOVA_3, DEEPGRAM_NOVA_3)

    paths.config_file().write_text("voice:\n  meeting_transcription: deepgram\n")
    assert (speech_model(), meeting_speech_model()) == (NEMOTRON_MULTILINGUAL, DEEPGRAM_NOVA_3)

    paths.config_file().write_text("voice:\n  speech_model: whisper-large\n")
    assert (speech_model(), meeting_speech_model()) == (
        NEMOTRON_MULTILINGUAL,
        NEMOTRON_MULTILINGUAL,
    )


@pytest.mark.anyio
async def test_local_recording_keeps_channels_and_times_across_windows(tmp_path: Path) -> None:
    audio = tmp_path / "meeting.wav"
    with wave.open(str(audio), "wb") as recording:
        recording.setparams((2, 2, 16000, 0, "NONE", "not compressed"))
        recording.writeframes(bytes(95 * 16000 * 4))
    executable = tmp_path / "nemo-speech"
    executable.write_text(
        f"#!{sys.executable}\n"
        """import json
import sys
from pathlib import Path

operation, source, *options = sys.argv[1:]
if operation == 'diarize':
    Path(options[options.index('--output') + 1]).write_text(json.dumps({
        'segments': [{'start': 0, 'end': 95, 'speaker': 1}],
    }))
else:
    output = Path(options[options.index('--output-dir') + 1])
    for window in Path(source).glob('*.wav'):
        role, index = window.stem.split('-')
        words = {
            ('remote', '0'): [('First.', 1), ('Overlap.', 91)],
            ('remote', '1'): [('Overlap.', 3)],
            ('mic', '0'): [('Aside.', 2), ('Mine.', 4)],
            ('mic', '1'): [],
        }[role, index]
        (output / (window.stem + '.json')).write_text(json.dumps({
            'words': [{'word': word, 'start': start, 'end': start + 0.3} for word, start in words],
        }))
"""
    )
    executable.chmod(0o700)

    parakeet = LocalModel("parakeet", "Parakeet", Pinned("parakeet.gguf", "", 0, ""))

    async def installed() -> Installed:
        return Installed(executable, tmp_path)

    meetings = ParakeetMeetings(parakeet, installed)
    result = await meetings.transcribe(audio, [], [{"start": 1.8, "end": 2.5}])

    assert result.turns == [
        {"at_sec": 1.0, "speaker": "Speaker 1", "text": "First."},
        {"at_sec": 4.0, "speaker": "You", "text": "Mine."},
        {"at_sec": 91.0, "speaker": "Speaker 1", "text": "Overlap."},
    ]


@pytest.mark.anyio
async def test_local_meeting_forwards_configured_language_and_omits_when_auto(
    tmp_path: Path,
) -> None:
    audio = tmp_path / "meeting.wav"
    with wave.open(str(audio), "wb") as recording:
        recording.setparams((2, 2, 16000, 0, "NONE", "not compressed"))
        recording.writeframes(bytes(16000 * 4))
    seen = tmp_path / "seen-args.json"
    executable = tmp_path / "nemo-speech"
    executable.write_text(
        f"#!{sys.executable}\n"
        f"""import json, sys
from pathlib import Path

operation, source, *options = sys.argv[1:]
if operation == 'transcribe':
    seen = Path({str(seen)!r})
    prior = json.loads(seen.read_text()) if seen.exists() else []
    prior.append(options)
    seen.write_text(json.dumps(prior))
    output = Path(options[options.index('--output-dir') + 1])
    for window in Path(source).glob('*.wav'):
        (output / (window.stem + '.json')).write_text(json.dumps({{'words': []}}))
"""
    )
    executable.chmod(0o700)
    model = LocalModel("nemotron", "Nemotron", Pinned("nemotron.gguf", "", 0, ""))

    async def installed() -> Installed:
        return Installed(executable, tmp_path)

    meetings = ParakeetMeetings(model, installed)
    await meetings.transcribe(audio, [], [])
    paths.config_file().write_text("voice:\n  language: auto\n")
    await meetings.transcribe(audio, [], [])

    calls = __import__("json").loads(seen.read_text())
    assert "--language" in calls[0]
    assert calls[0][calls[0].index("--language") + 1] == "en"
    assert "--language" not in calls[1]
