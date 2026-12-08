"""Vault-sealed Deepgram speech key for self-hosted profiles (especially Windows, where local
Parakeet has no native runtime binary) and runtime speech-model resolution."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from atlas import config, config_voice, paths, speech_models
from atlas.credential_values import remember
from atlas.integrations import tokens

if TYPE_CHECKING:
    from atlas.local_models import LocalModels

DEEPGRAM_KEY_FILE = "speech_deepgram.json"


def saved_deepgram_key() -> str | None:
    """The Vault-sealed Deepgram key saved via Settings › Voice, if present."""
    path = paths.credentials_dir() / DEEPGRAM_KEY_FILE
    if not path.is_file():
        return None
    try:
        stored = tokens.read_private(path)
    except (FileNotFoundError, OSError, ValueError):
        return None
    if isinstance(stored, dict):
        key = cast(dict[str, object], stored).get("key")
        if isinstance(key, str) and key.strip():
            remember(key.strip())
            return key.strip()
    return None


def deepgram_key() -> str | None:
    """The profile's Deepgram API key: Vault-sealed credential file first, then `DEEPGRAM_API_KEY`
    from the engine's environment."""
    return saved_deepgram_key() or config.secret(speech_models.DEEPGRAM_NOVA_3.key)


def save_deepgram_key(api_key: str) -> None:
    """Seal `api_key` into `credentials/speech_deepgram.json` with `write_private`."""
    cleaned = api_key.strip()
    if not cleaned:
        raise ValueError("Paste a Deepgram API key first.")
    remember(cleaned)
    tokens.write_private(paths.credentials_dir() / DEEPGRAM_KEY_FILE, {"key": cleaned})


def remove_deepgram_key() -> None:
    """Remove the sealed Deepgram key file from the profile's credentials folder."""
    (paths.credentials_dir() / DEEPGRAM_KEY_FILE).unlink(missing_ok=True)


def effective_speech_model() -> speech_models.SpeechModel:
    """The active speech model: explicit `voice.speech_model` in `config.yaml`, else Deepgram
    whenever a sealed or environment Deepgram key is present, else local Parakeet."""
    chosen = config_voice.chosen_speech_model()
    if chosen is not None:
        return chosen
    return speech_models.DEEPGRAM_NOVA_3 if deepgram_key() else speech_models.DEFAULT


def effective_meeting_speech_model(
    models: LocalModels | None = None,
) -> speech_models.SpeechModel:
    """The active speech model for meetings: explicit `voice.speech_model` or
    `meeting_transcription: deepgram`, else Deepgram whenever the user saved a sealed Deepgram key
    or local Parakeet is unsupported on this computer (Windows) and any Deepgram key is set, else
    local Parakeet."""
    chosen = config_voice.chosen_speech_model()
    if chosen is not None:
        return chosen
    configured = config_voice.meeting_speech_model()
    if not isinstance(configured, speech_models.LocalModel):
        return configured
    if saved_deepgram_key():
        return speech_models.DEEPGRAM_NOVA_3
    if models is not None and models.state(configured) == "unsupported" and deepgram_key():
        return speech_models.DEEPGRAM_NOVA_3
    return configured
