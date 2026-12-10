"""The video understanding models Atlas can watch videos with: cloud native video models (Gemini),
cloud vision models paired with Atlas's frame + speech pipeline (OpenAI, Anthropic, OpenRouter,
DeepSeek, Kimi), and the user's own local model server (Ollama, LM Studio, llama-server, vLLM).

config.yaml's `video_model:` names the chosen model id, and `video_server:` holds the local server
address and model when configured. All cloud providers share keys in `provider_keys`."""

import logging
from dataclasses import dataclass
from typing import Literal, cast

from atlas import config, provider_keys
from atlas.model_providers import PROVIDERS

logger = logging.getLogger(__name__)

type CloudVideoProviderId = Literal[
    "gemini", "openai", "anthropic", "openrouter", "deepseek", "kimi"
]
type VideoProviderId = CloudVideoProviderId | Literal["model-server"]
type VideoMode = Literal["native", "composite"]

SERVER_KEY_NAME = "VIDEO_SERVER_API_KEY"
SERVER_MODELS: tuple[str, ...] = (
    "qwen2.5vl:7b",
    "qwen3-vl:8b",
    "gemma3:12b",
    "llama3.2-vision:11b",
)


@dataclass(frozen=True)
class VideoProvider:
    """A provider Atlas watches videos through; cloud providers share keys via `provider_keys`."""

    id: VideoProviderId
    name: str
    key: str | None
    keys_at: str | None
    mode: VideoMode
    models: tuple[str, ...] = ()


@dataclass(frozen=True)
class VideoModel:
    """One video understanding model: native video API or composite keyframes + speech."""

    id: str
    name: str
    provider: VideoProvider
    model: str
    mode: VideoMode
    cannot: str = ""

    @property
    def key(self) -> str | None:
        return self.provider.key


@dataclass(frozen=True)
class LocalVideoServer:
    """The user's local OpenAI-compatible vision model server for offline video understanding."""

    address: str
    model: str


GEMINI = VideoProvider(
    "gemini",
    "Google Gemini",
    "GEMINI_API_KEY",
    "https://aistudio.google.com/apikey",
    "native",
    ("gemini-3.1-pro", "gemini-3.8-flash", "gemini-2.5-flash"),
)
OPENAI = VideoProvider(
    "openai",
    "OpenAI",
    "OPENAI_API_KEY",
    "https://platform.openai.com/api-keys",
    "composite",
    ("gpt-6-luna", "gpt-5.6-luna"),
)
ANTHROPIC = VideoProvider(
    "anthropic",
    "Anthropic",
    "ANTHROPIC_API_KEY",
    "https://platform.claude.com/settings/keys",
    "composite",
    ("claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"),
)
OPENROUTER = VideoProvider(
    "openrouter",
    "OpenRouter",
    "OPENROUTER_API_KEY",
    "https://openrouter.ai/settings/keys",
    "composite",
    ("google/gemini-3.1-pro", "anthropic/claude-sonnet-5.5", "qwen/qwen2.5-vl-72b-instruct"),
)
DEEPSEEK = VideoProvider(
    "deepseek",
    "DeepSeek",
    "DEEPSEEK_API_KEY",
    "https://platform.deepseek.com/api_keys",
    "composite",
    ("deepseek-flash", "deepseek-v4-pro"),
)
KIMI = VideoProvider(
    "kimi",
    "Kimi",
    "MOONSHOT_API_KEY",
    "https://platform.kimi.ai/console/api-keys",
    "composite",
    ("kimi-k3.1-pro", "kimi-k3.1-pro-highspeed"),
)
LOCAL_SERVER = VideoProvider(
    "model-server",
    "Local server",
    SERVER_KEY_NAME,
    None,
    "composite",
    SERVER_MODELS,
)

GEMINI_3_1_PRO = VideoModel(
    "gemini-3.1-pro",
    "Gemini 3.1 Pro",
    GEMINI,
    "gemini-3.1-pro",
    "native",
    cannot="",
)
OPENAI_GPT_6 = VideoModel(
    "openai-gpt-6-luna",
    "GPT-6 Luna",
    OPENAI,
    "gpt-6-luna",
    "composite",
    cannot="Watches sampled video frames paired with Atlas's speech transcript.",
)
ANTHROPIC_SONNET = VideoModel(
    "anthropic-claude-sonnet-5-5",
    "Claude Sonnet 5.5",
    ANTHROPIC,
    "claude-sonnet-5-5",
    "composite",
    cannot="Watches sampled video frames paired with Atlas's speech transcript.",
)
OPENROUTER_GEMINI = VideoModel(
    "openrouter-google-gemini-3.1-pro",
    "Gemini 3.1 Pro",
    OPENROUTER,
    "google/gemini-3.1-pro",
    "composite",
    cannot="Watches sampled video frames paired with Atlas's speech transcript.",
)
DEEPSEEK_FLASH = VideoModel(
    "deepseek-flash",
    "DeepSeek Flash",
    DEEPSEEK,
    "deepseek-flash",
    "composite",
    cannot="Watches sampled video frames paired with Atlas's speech transcript.",
)
KIMI_K3_1 = VideoModel(
    "kimi-k3.1-pro",
    "Kimi K3.1 Pro",
    KIMI,
    "kimi-k3.1-pro",
    "composite",
    cannot="Watches sampled video frames paired with Atlas's speech transcript.",
)

CLOUD_CHOICES: tuple[VideoModel, ...] = (
    GEMINI_3_1_PRO,
    OPENAI_GPT_6,
    ANTHROPIC_SONNET,
    OPENROUTER_GEMINI,
    DEEPSEEK_FLASH,
    KIMI_K3_1,
)
UNCHOSEN: VideoModel = GEMINI_3_1_PRO


def of_provider(provider_id: CloudVideoProviderId) -> VideoModel:
    """Default video model for cloud `provider_id`."""
    return next(model for model in CLOUD_CHOICES if model.provider.id == provider_id)


def for_provider(provider_id: CloudVideoProviderId, model_name: str | None = None) -> VideoModel:
    """Resolve `model_name` under cloud `provider_id`, falling back to its default."""
    default = of_provider(provider_id)
    if model_name is None:
        return default
    clean = model_name.strip()
    if not clean or clean == default.model:
        return default
    return VideoModel(
        id=f"{provider_id}:{clean}",
        name=clean,
        provider=default.provider,
        model=clean,
        mode=default.mode,
        cannot=default.cannot,
    )


def local_model(model_name: str) -> VideoModel:
    """Build a `VideoModel` targeting the user's configured local model server."""
    clean = model_name.strip()
    return VideoModel(
        id=f"model-server:{clean}",
        name=clean,
        provider=LOCAL_SERVER,
        model=clean,
        mode="composite",
        cannot="Runs locally with sampled frames and your speech model.",
    )


def choice(model_id: str) -> VideoModel | None:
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


def server() -> LocalVideoServer | None:
    """The configured local video model server from config.yaml's `video_server:`."""
    raw = config.setting("video_server")
    if not isinstance(raw, dict):
        return None
    mapping = cast(dict[str, object], raw)
    address = mapping.get("address")
    model = mapping.get("model")
    if isinstance(address, str) and address.strip() and isinstance(model, str) and model.strip():
        return LocalVideoServer(address=address.strip(), model=model.strip())
    return None


def save_server(address: str, model: str, *, key: str | None = None) -> VideoModel:
    """Persist local video server settings and activate its model."""
    clean_address = address.strip().rstrip("/")
    clean_model = model.strip()
    config.save_value("video_server", {"address": clean_address, "model": clean_model})
    if key is not None:
        provider_keys.save(SERVER_KEY_NAME, key)
    selected = local_model(clean_model)
    choose(selected)
    return selected


def remove_server() -> None:
    """Forget the configured local video model server and clear its selection if active."""
    if config.setting("video_server") is not None:
        config.save_line("video_server", "null")
    provider_keys.remove(SERVER_KEY_NAME)
    current = chosen()
    if current is not None and current.provider.id == "model-server":
        forget()


def chosen() -> VideoModel | None:
    """The video model named by config.yaml's `video_model:`; None when unset or unknown."""
    named = config.setting("video_model")
    if named is None:
        return None
    model = choice(str(named))
    if model is None:
        logger.warning("video_model %r is no model Atlas knows", named)
    return model


def choose(model: VideoModel) -> None:
    """Watch videos with `model` from now on."""
    config.save_value("video_model", model.id)


def forget() -> None:
    """Clear `video_model:` so video watching falls back to `UNCHOSEN` when keyed."""
    if config.setting("video_model") is not None:
        config.save_line("video_model", "null")


def is_ready(model: VideoModel) -> bool:
    """Whether `model` has the credentials or local server address needed to run."""
    if model.provider.id == "model-server":
        return server() is not None
    return bool(model.key and provider_keys.value(model.key))


def in_use() -> VideoModel | None:
    """The active video understanding model, or None when none is configured and ready."""
    selected = chosen()
    if selected is not None:
        return selected if is_ready(selected) else None
    return UNCHOSEN if is_ready(UNCHOSEN) else None


def watches_videos() -> bool:
    """Whether Atlas has a ready video model: the user's configured Video model (cloud or local),
    else each video Subagent type's default model in models.yaml when its key is present."""
    if chosen() is not None:
        return in_use() is not None
    return config.watches_videos()


def input_budget(model: str) -> int | None:
    """Configured context budget for the active video model, or None when `model` isn't it."""
    active = in_use()
    if active is not None and active.model == model:
        return PROVIDERS[active.provider.id].request_budget
    return None
