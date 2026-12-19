"""Settings › Speech on the wire: the speech models Atlas can hear the user with, the one chosen,
each local model's download, and each cloud provider's key (speech.get, .choose, .download,
.cancel, .delete, .save_key, .test_key, .remove_key). A key crosses the wire only into the engine,
on the user's own save; no answer ever holds one."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed

type SpeechLanguages = Literal["english", "multilingual"]
# A local model on this computer: on disk, downloading, not there, its last download failed, or
# this computer can't run it (no pinned runtime, as on Windows).
type LocalSpeechState = Literal["installed", "downloading", "missing", "failed", "unsupported"]
type LocalTtsState = Literal["installed", "downloading", "missing", "failed"]
type TtsBackendId = Literal["kokoro-82m-onnx", "tts-server", "deepgram-aura-2"]
type SpeechProviderId = Literal[
    "deepgram", "openai", "groq", "elevenlabs", "assemblyai", "mistral", "gemini"
]
# Where a provider's key is read from: pasted in Settings (the key file), or given to the
# engine's service (its environment), which Remove can't take away.
type ProviderKeyFrom = Literal["key_file", "environment"]


class LocalSpeechModelView(BaseModel):
    """A model that hears the user on this computer, free, and how far its download is.

    While it downloads, how many bytes have arrived of how many (the runtime's too on a first one).
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    languages: SpeechLanguages
    languages_said: str
    bytes: int
    state: LocalSpeechState
    received: int | None = None
    total: int | None = None


class SpeechProviderView(BaseModel):
    """A company that hears the user on its own servers with the user's own key.

    Where they make one, and where the key Atlas has is read from (None: no key).
    """

    model_config = ConfigDict(extra="forbid")

    id: SpeechProviderId
    name: str
    keys_at: str
    key_from: ProviderKeyFrom | None


class CloudSpeechModelView(BaseModel):
    """One provider's model the user can listen with once its key is there."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    provider: SpeechProviderView
    model: str = ""
    models: list[str] = Field(default_factory=list)


class SpeechLanguageOption(BaseModel):
    """One selectable speech recognition language (or `auto` for multilingual auto-detection)."""

    model_config = ConfigDict(extra="forbid")

    code: str
    name: str


class SpeechVoiceOption(BaseModel):
    """One selectable voice for Atlas's voice memos."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    note: str


def _no_languages() -> list[SpeechLanguageOption]:
    return []


def _no_voices() -> list[SpeechVoiceOption]:
    return []


class LocalTtsModelView(BaseModel):
    """Built-in local ONNX voice-memo TTS model and its download state."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    summary: str
    bytes: int
    state: LocalTtsState
    received: int | None = None
    total: int | None = None
    voices: list[SpeechVoiceOption] = Field(default_factory=_no_voices)


class LocalTtsServerView(BaseModel):
    """Optional OpenAI-compatible local TTS server (such as Voicebox or Qwen3-TTS)."""

    model_config = ConfigDict(extra="forbid")

    address: str | None = None
    model: str | None = None
    voice: str | None = None
    models: list[str] = Field(default_factory=list)
    key_from: ProviderKeyFrom | None = None


class CloudTtsView(BaseModel):
    """Cloud Deepgram Aura-2 TTS backend for voice memos."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    available: bool
    voices: list[SpeechVoiceOption] = Field(default_factory=_no_voices)


class TtsView(BaseModel):
    """Active voice-memo speaking backend, voice, and available local/server/cloud backends."""

    model_config = ConfigDict(extra="forbid")

    chosen: TtsBackendId
    voice: str
    local: LocalTtsModelView
    server: LocalTtsServerView
    cloud: CloudTtsView


class SpeechView(BaseModel):
    """Every model Atlas can hear the user with, in Settings' order, the one chosen, and the
    user's speech language and voice-memo voice preferences.

    The chosen one hears Dictate, Compose, recordings and videos sent in chat, and meetings.
    """

    model_config = ConfigDict(extra="forbid")

    chosen: str
    local: list[LocalSpeechModelView]
    cloud: list[CloudSpeechModelView]
    language: str = "auto"
    voice: str = "af_heart"
    languages: list[SpeechLanguageOption] = Field(default_factory=_no_languages)
    voices: list[SpeechVoiceOption] = Field(default_factory=_no_voices)
    tts: TtsView | None = None


class SpeechPreferencesParams(Keyed):
    """Update the user's speech language (`auto` for multilingual auto-detect, or an ISO code)
    and/or Deepgram Aura-2 voice-memo voice."""

    language: Annotated[str, Field(min_length=1, max_length=32)] | None = None
    voice: Annotated[str, Field(min_length=1, max_length=100)] | None = None


class SpeechGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SpeechModelParams(Keyed):
    """The model a choice, a download, a cancel or a delete is for, by its id."""

    model: Annotated[str, Field(min_length=1, max_length=200)]


class SpeechSaveKeyParams(Keyed):
    """The key the user pasted for `provider`, tried on a short clip before it is kept. When `key`
    is omitted, keeps the already-saved key to switch `model`."""

    provider: SpeechProviderId
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None
    model: Annotated[str, Field(max_length=200)] | None = None


class SpeechProviderParams(Keyed):
    provider: SpeechProviderId


class SpeechKeyResult(BaseModel):
    """Whether the key heard Atlas's short clip, said plainly, and the models after it.

    "Your Groq key works.", or why not.
    """

    model_config = ConfigDict(extra="forbid")

    works: bool
    said: str
    speech: SpeechView


class TtsModelParams(Keyed):
    """The TTS backend or local TTS model a choose, download, cancel, or delete call is for."""

    model: Annotated[str, Field(min_length=1, max_length=200)]


class TtsSaveServerParams(Keyed):
    """Address, model, voice, and optional API key for an OpenAI-compatible local TTS server."""

    address: Annotated[str, Field(min_length=1, max_length=512)]
    model: Annotated[str, Field(min_length=1, max_length=200)]
    voice: Annotated[str, Field(min_length=1, max_length=100)]
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None


class TtsRemoveServerParams(Keyed):
    """Disconnect the configured local TTS server."""


class TtsServerResult(BaseModel):
    """Whether the local TTS server answered with audio and the updated SpeechView."""

    model_config = ConfigDict(extra="forbid")

    works: bool
    said: str
    speech: SpeechView
