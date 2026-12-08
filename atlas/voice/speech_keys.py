"""Speech provider API keys kept sealed in the profile's credentials folder (`write_private`) or
read from the engine's environment and Vault model keys."""

import sqlite3
from pathlib import Path
from typing import Literal, cast

from atlas import config, config_voice, paths, provider_keys
from atlas.credential_values import remember
from atlas.integrations import tokens
from atlas.speech_models import SpeechModel
from atlas.store import model_keys
from atlas.store.vault import VaultUnavailable

_FILENAME = "speech-keys.json"


def _store_path() -> Path:
    return paths.credentials_dir() / _FILENAME


def _read_saved() -> dict[str, str]:
    try:
        stored = tokens.read_private(_store_path())
    except (FileNotFoundError, OSError, ValueError, tokens.CredentialsShut):
        return {}
    if not isinstance(stored, dict):
        return {}
    entries = cast(dict[object, object], stored)
    return {
        k: v.strip()
        for k, v in entries.items()
        if isinstance(k, str) and isinstance(v, str) and v.strip()
    }


def deepgram_source() -> Literal["env", "saved"] | None:
    if config.secret("DEEPGRAM_API_KEY"):
        return "env"
    if provider_keys.value("DEEPGRAM_API_KEY") or _read_saved().get("deepgram"):
        return "saved"
    return None


def deepgram_key() -> str | None:
    """Active Deepgram API key from key file, environment, or sealed profile credentials."""
    if key := provider_keys.value("DEEPGRAM_API_KEY"):
        remember(key)
        return key
    saved = _read_saved().get("deepgram") or None
    remember(saved)
    return saved


def save_deepgram_key(api_key: str) -> None:
    cleaned = api_key.strip()
    if not cleaned:
        raise ValueError("Deepgram API key cannot be empty.")
    remember(cleaned)
    data = _read_saved()
    data["deepgram"] = cleaned
    tokens.write_private(_store_path(), data)


def remove_deepgram_key() -> None:
    path = _store_path()
    data = _read_saved()
    if "deepgram" not in data:
        return
    del data["deepgram"]
    if data:
        tokens.write_private(path, data)
    else:
        path.unlink(missing_ok=True)


def openai_key(connection: sqlite3.Connection | None = None) -> str | None:
    """Active OpenAI API key from key file, environment, or Vault-saved OpenAI model key."""
    if key := provider_keys.value("OPENAI_API_KEY"):
        return key
    if connection is None:
        return None
    try:
        saved = model_keys.opened(connection)
    except (sqlite3.Error, ValueError, RuntimeError, VaultUnavailable):
        return None
    if saved is not None and saved.own.provider == "openai":
        value = saved.key.get_secret_value().strip()
        return value or None
    return None


def active_speech_model(connection: sqlite3.Connection | None = None) -> SpeechModel:
    """Resolve the active speech model including sealed Deepgram and Vault OpenAI keys."""
    return config_voice.speech_model(
        has_deepgram=bool(deepgram_key()),
        has_openai=bool(openai_key(connection)),
    )


def active_meeting_speech_model(connection: sqlite3.Connection | None = None) -> SpeechModel:
    """Resolve the active meeting speech model including sealed Deepgram and Vault OpenAI keys."""
    return config_voice.meeting_speech_model(
        has_deepgram=bool(deepgram_key()),
        has_openai=bool(openai_key(connection)),
    )
