"""The speech model the user chooses in Settings › Speech is kept in config.yaml's `voice:` and is
what every later listen reads."""

import re

from atlas import config, paths
from atlas.config_voice import speech_model, voice_keyterms
from atlas.speech_models import (
    GROQ_WHISPER,
    LOCAL,
    LOCAL_MODELS,
    PARAKEET_V2,
)


def test_a_chosen_model_is_read_back_and_the_users_other_voice_settings_stay() -> None:
    paths.config_file().write_text(
        "timezone: Europe/Berlin\nvoice:\n  keyterms: [Esoteria]\n"
        "  meeting_transcription: deepgram\n"
    )

    config.save_speech_model(GROQ_WHISPER.id)
    assert speech_model() == GROQ_WHISPER

    config.save_speech_model(PARAKEET_V2.id)
    assert speech_model() == PARAKEET_V2
    assert voice_keyterms() == ("Esoteria",)
    assert "timezone: Europe/Berlin" in paths.config_file().read_text()


def test_every_local_model_is_pinned_to_a_whole_sha256() -> None:
    for model in LOCAL:
        assert re.fullmatch(r"[0-9a-f]{64}", model.weights.sha256), model.id
        assert model.weights.url.endswith(f"/{model.weights.name}"), model.id
    for model in LOCAL_MODELS:
        assert re.fullmatch(r"[0-9a-f]{64}", model.weights.sha256), model.id
