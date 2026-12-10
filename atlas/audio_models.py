"""Native audio understanding models Atlas can listen to raw sound with (music, tone, emotion,
sound effects, audio quality, and spoken content): cloud providers sharing `provider_keys`, and
the user's own local model server (Ollama, LM Studio, llama-server, vLLM).

config.yaml's `audio_model:` names the chosen model id, and `audio_server:` holds the local server
address and model when configured."""

import logging
from dataclasses import dataclass
from typing import Literal, cast

from atlas import config, config_voice, provider_keys, speech_models

logger = logging.getLogger(__name__)

type CloudAudioProviderId = Literal["gemini", "openai", "mistral", "openrouter"]
type AudioProviderId = CloudAudioProviderId | Literal["model-server"]

SERVER_KEY_NAME = "AUDIO_SERVER_API_KEY"
SERVER_MODELS: tuple[str, ...] = (
    "qwen2.5-omni:7b",
    "gemma3n:e4b",
    "voxtral-mini:3b",
)


@dataclass(frozen=True)
class AudioProvider:
    """A cloud or local provider that understands raw audio waveforms."""

    id: AudioProviderId
    name: str
    key: str | None
    keys_at: str | None
    models: tuple[str, ...] = ()


@dataclass(frozen=True)
class AudioModel:
    """One native audio understanding model."""

    id: str
    name: str
    provider: AudioProvider
    model: str
    cannot: str = ""

    @property
    def key(self) -> str | None:
        return self.provider.key


@dataclass(frozen=True)
class LocalAudioServer:
    """The user's local OpenAI-compatible audio model server for offline audio understanding."""

    address: str
    model: str


GEMINI = AudioProvider(
    "gemini",
    "Google Gemini",
    "GEMINI_API_KEY",
    "https://aistudio.google.com/apikey",
    ("gemini-2.5-flash", "gemini-3.1-pro", "gemini-3.8-flash"),
)
OPENAI = AudioProvider(
    "openai",
    "OpenAI",
    "OPENAI_API_KEY",
    "https://platform.openai.com/api-keys",
    ("gpt-audio", "gpt-4o-audio-preview"),
)
MISTRAL = AudioProvider(
    "mistral",
    "Mistral",
    "MISTRAL_API_KEY",
    "https://console.mistral.ai/api-keys",
    ("voxtral-small-latest", "voxtral-mini-latest"),
)
OPENROUTER = AudioProvider(
    "openrouter",
    "OpenRouter",
    "OPENROUTER_API_KEY",
    "https://openrouter.ai/settings/keys",
    ("google/gemini-2.5-flash", "google/gemini-3.1-pro", "openai/gpt-audio"),
)
LOCAL_SERVER = AudioProvider(
    "model-server",
    "Local server",
    SERVER_KEY_NAME,
    None,
    SERVER_MODELS,
)

GEMINI_FLASH = AudioModel(
    "gemini-2.5-flash",
    "Gemini 2.5 Flash",
    GEMINI,
    "gemini-2.5-flash",
    cannot="",
)
OPENAI_AUDIO = AudioModel(
    "openai-gpt-audio",
    "GPT Audio",
    OPENAI,
    "gpt-audio",
    cannot="Takes WAV and MP3 audio clips.",
)
MISTRAL_VOXTRAL = AudioModel(
    "mistral-voxtral-small-latest",
    "Voxtral Small",
    MISTRAL,
    "voxtral-small-latest",
    cannot="",
)
OPENROUTER_GEMINI = AudioModel(
    "openrouter-google-gemini-2.5-flash",
    "Gemini 2.5 Flash",
    OPENROUTER,
    "google/gemini-2.5-flash",
    cannot="Needs credits on your OpenRouter account.",
)

CLOUD_CHOICES: tuple[AudioModel, ...] = (
    GEMINI_FLASH,
    OPENAI_AUDIO,
    MISTRAL_VOXTRAL,
    OPENROUTER_GEMINI,
)
UNCHOSEN: AudioModel = GEMINI_FLASH


def of_provider(provider_id: CloudAudioProviderId) -> AudioModel:
    """Default native audio model for cloud `provider_id`."""
    return next(model for model in CLOUD_CHOICES if model.provider.id == provider_id)


def for_provider(provider_id: CloudAudioProviderId, model_name: str | None = None) -> AudioModel:
    """Resolve `model_name` under cloud `provider_id`, falling back to its default."""
    default = of_provider(provider_id)
    if model_name is None:
        return default
    clean = model_name.strip()
    if not clean or clean == default.model:
        return default
    return AudioModel(
        id=f"{provider_id}:{clean}",
        name=clean,
        provider=default.provider,
        model=clean,
        cannot=default.cannot,
    )


def local_model(model_name: str) -> AudioModel:
    """Build an `AudioModel` targeting the user's configured local model server."""
    clean = model_name.strip()
    return AudioModel(
        id=f"model-server:{clean}",
        name=clean,
        provider=LOCAL_SERVER,
        model=clean,
        cannot="Runs locally on your audio-capable model server.",
    )


def choice(model_id: str) -> AudioModel | None:
    """Resolve `model_id` among built-in cloud models, `<provider>:<model>`, or `model-server:`."""
    found = next((model for model in CLOUD_CHOICES if model.id == model_id), None)
    if found is not None:
        return found
    if ":" in model_id:
        provider_part, model_part = model_id.split(":", 1)
        clean = model_part.strip()
        if not clean:
            return None
        if provider_part == "model-server":
            return local_model(clean)
        default = next((m for m in CLOUD_CHOICES if m.provider.id == provider_part), None)
        if default is not None and default.provider.id != "model-server":
            return for_provider(default.provider.id, clean)
    return None


def server() -> LocalAudioServer | None:
    """The configured local audio model server from config.yaml's `audio_server:`."""
    raw = config.setting("audio_server")
    if not isinstance(raw, dict):
        return None
    mapping = cast(dict[str, object], raw)
    address = mapping.get("address")
    model = mapping.get("model")
    if isinstance(address, str) and address.strip() and isinstance(model, str) and model.strip():
        return LocalAudioServer(address=address.strip(), model=model.strip())
    return None


def save_server(address: str, model: str, *, key: str | None = None) -> AudioModel:
    """Persist local audio server settings and activate its model."""
    clean_address = address.strip().rstrip("/")
    clean_model = model.strip()
    config.save_value("audio_server", {"address": clean_address, "model": clean_model})
    if key is not None:
        provider_keys.save(SERVER_KEY_NAME, key)
    selected = local_model(clean_model)
    choose(selected)
    return selected


def remove_server() -> None:
    """Forget the configured local audio model server and clear its selection if active."""
    if config.setting("audio_server") is not None:
        config.save_line("audio_server", "null")
    provider_keys.remove(SERVER_KEY_NAME)
    current = chosen()
    if current is not None and current.provider.id == "model-server":
        forget()


def chosen() -> AudioModel | None:
    """The audio model named by config.yaml's `audio_model:`; None when unset or unknown."""
    named = config.setting("audio_model")
    if named is None:
        return None
    model = choice(str(named))
    if model is None:
        logger.warning("audio_model %r is no model Atlas knows", named)
    return model


def choose(model: AudioModel) -> None:
    """Understand raw audio with `model` from now on."""
    config.save_value("audio_model", model.id)


def forget() -> None:
    """Clear `audio_model:` so native audio falls back to `UNCHOSEN` when keyed."""
    if config.setting("audio_model") is not None:
        config.save_line("audio_model", "null")


def is_ready(model: AudioModel) -> bool:
    """Whether `model` has the credentials or local server address needed to run."""
    if model.provider.id == "model-server":
        return server() is not None
    return bool(model.key and provider_keys.value(model.key))


def in_use() -> AudioModel | None:
    """The active native audio understanding model, or None when none is configured and ready."""
    selected = chosen()
    if selected is not None:
        return selected if is_ready(selected) else None
    return UNCHOSEN if is_ready(UNCHOSEN) else None


def listens_to_audio() -> bool:
    """Whether Atlas can listen to audio: an active native Audio model is ready, or Speech
    transcription is ready (local speech runtime supported, or the chosen cloud speech key is
    present)."""
    if in_use() is not None:
        return True
    speech = config_voice.speech_model()
    if isinstance(speech, speech_models.LocalSpeechModel):
        return speech_models.runtime_supported()
    return bool(provider_keys.value(speech.key))


_PROVIDER_BUDGETS: dict[AudioProviderId, int] = {
    "gemini": 900_000,
    "openai": 128_000,
    "mistral": 128_000,
    "openrouter": 128_000,
    "model-server": 128_000,
}


def input_budget(model: str) -> int | None:
    """Configured context budget for the active Audio model, or None when `model` isn't it."""
    active = in_use()
    if active is not None and active.model == model:
        return _PROVIDER_BUDGETS.get(active.provider.id, 128_000)
    return None
