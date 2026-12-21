"""The speech models Atlas can use, each declared once: the local ones it downloads and runs on
this computer (through the pinned NeMo-Speech.cpp runtime, and the voice detector through ONNX
Runtime), and the cloud ones it reaches with the user's own key. config.yaml's `voice:
speech_model:` names one of `CHOICES` by its id (`config_voice.speech_model`); `local_models`
downloads and checks the pins; Settings › Speech lists `CHOICES` in order. A new local model is
one `LocalSpeechModel` here, and a new cloud service one `SpeechProvider` and its `CloudModel`,
with its request in `voice.cloud_speech`."""

import platform
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Pinned:
    """A file Atlas downloads, kept only when it has exactly this size and SHA-256."""

    name: str
    url: str
    size: int
    sha256: str


# What a local model hears: English only, or many languages (which ones, its `languages_said`).
type Languages = Literal["english", "multilingual"]


@dataclass(frozen=True)
class LocalModel:
    """A model Atlas runs on this computer; `weights` is its file: what the runtime's `--model`
    names, or the voice detector's ONNX model."""

    id: str
    name: str
    weights: Pinned


@dataclass(frozen=True)
class LocalSpeechModel(LocalModel):
    """A local model that hears words, which the user may listen with."""

    languages: Languages
    # The languages in the user's words, for Settings: "English", "25 European languages".
    languages_said: str
    streaming: bool = False


# The cloud services the user may bring a key to, by the id Atlas knows each by.
type ProviderId = Literal[
    "deepgram", "openai", "groq", "elevenlabs", "assemblyai", "mistral", "gemini"
]


@dataclass(frozen=True)
class SpeechProvider:
    """A company that hears speech on its own servers with the user's key, which the key file
    (or the engine's environment) holds under `key`; `keys_at` is where the user makes one."""

    id: ProviderId
    name: str
    key: str
    keys_at: str
    models: tuple[str, ...] = ()


@dataclass(frozen=True)
class CloudModel:
    """One of `provider`'s models, `model` being the provider's own id for it."""

    id: str
    name: str
    provider: SpeechProvider
    model: str

    @property
    def key(self) -> str:
        return self.provider.key


type SpeechModel = LocalSpeechModel | CloudModel

RUNTIME_VERSION = "0.3.1"
# (backend, archive bytes, sha256) from NVIDIA/NeMo-Speech.cpp v0.3.1 SHA256SUMS.
RUNTIMES: dict[tuple[str, str], tuple[str, int, str]] = {
    ("linux", "x86_64"): (
        "cpu",
        9620111,
        "3613e32436ed8a760b6faafdb70121c53fe2a39341df33182fd946685d712e68",
    ),
    ("linux", "aarch64"): (
        "cpu",
        9075313,
        "8d419001d733b0bda8611b38be3f4db13df2efe01d7f56c9be75f140877afdb5",
    ),
    ("macos", "x86_64"): (
        "cpu",
        7754922,
        "4cbb90da580458391f768f4f3c4cb3650b0e5837972f06a84e231923577bbc1a",
    ),
    ("macos", "aarch64"): (
        "metal",
        7251038,
        "97f776f7dfb2c17c591105b1fab5125908ce7ac235d8d34fe0193e47595df326",
    ),
}

PARAKEET_V3 = LocalSpeechModel(
    "parakeet-tdt-0.6b-v3",
    "Parakeet v3",
    Pinned(
        "parakeet-tdt-0.6b-v3.q8_0.gguf",
        "https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3/resolve/"
        "541d1f99c6b0c3cd0b11a95167540bb8edefd82b/parakeet-tdt-0.6b-v3.q8_0.gguf",
        713975456,
        "e3880d0aaaaf2c308ea2c35016b2b895c423eb3fda924c1b463d1c19b7f4d32e",
    ),
    "multilingual",
    "25 European languages",
)
# NVIDIA publishes v2 only as a .nemo checkpoint: these are its weights converted to the runtime's
# GGUF by the runtime's own converter (convert_model.py), made for Goscriber by opragmatico, CC
# BY 4.0. Not an NVIDIA release.
PARAKEET_V2 = LocalSpeechModel(
    "parakeet-tdt-0.6b-v2",
    "Parakeet v2",
    Pinned(
        "parakeet-tdt-0.6b-v2.q8_0.gguf",
        "https://huggingface.co/opragmatico/parakeet-tdt-0.6b-v2-nemo-speech-gguf/resolve/"
        "da0de3b9ff0f0b219b71bee25e9ef296f0d9cf8c/parakeet-tdt-0.6b-v2.q8_0.gguf",
        700133856,
        "ad2c2e6ccd12c0f0a23ccd4f3a7d1145978d59a7172a10f3ba23db117909d0cd",
    ),
    "english",
    "English",
)
NEMOTRON_ENGLISH = LocalSpeechModel(
    "nemotron-speech-streaming-en-0.6b",
    "Nemotron English",
    Pinned(
        "nemotron-speech-streaming-en-0.6b.q8_0.gguf",
        "https://huggingface.co/nvidia/nemotron-speech-streaming-en-0.6b/resolve/"
        "ebe59e5a817142986528bbbee5dba8db7b38ed50/nemotron-speech-streaming-en-0.6b.q8_0.gguf",
        699872960,
        "d9a01898d2a611c8764e23a1c2f45e70bbd5a425dc4de93692ac951dd603812d",
    ),
    "english",
    "English",
    streaming=True,
)
# Hears 40 and more languages, Hindi and Japanese among them, which Parakeet v3 doesn't.
NEMOTRON_MULTILINGUAL = LocalSpeechModel(
    "nemotron-3.5-asr-streaming-0.6b",
    "Nemotron multilingual",
    Pinned(
        "nemotron-3.5-asr-streaming-0.6b.q8_0.gguf",
        "https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b/resolve/"
        "1c8deaecc64b91f034d73e08dd8b64625eb3395d/nemotron-3.5-asr-streaming-0.6b.q8_0.gguf",
        741548352,
        "a5c435f294eea8f88ce68dd27b8c3bfea7f777cb2fbba04fcd30eaa555f429ae",
    ),
    "multilingual",
    "40 and more languages",
    streaming=True,
)
SPEAKER_LABELS = LocalModel(
    "nemotron-3-diarization",
    "Nemotron speaker labels",
    Pinned(
        "Nemotron-3-Diarization.q8_0.gguf",
        "https://huggingface.co/nvidia/Nemotron-3-Diarization/resolve/"
        "52a432672732425e4c19765b9fec9b5810e6f4ba/Nemotron-3-Diarization.q8_0.gguf",
        107012128,
        "08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1",
    ),
)
# Silero VAD v6.2 (MIT, github.com/snakers4/silero-vad, in THIRD_PARTY_NOTICES.md): which 32 ms of
# a Dictate or Compose take hold a voice, so only those reach the local model.
VOICE_DETECTOR = LocalModel(
    "silero-vad-6.2",
    "Silero voice detector",
    Pinned(
        "silero-vad-6.2.onnx",
        "https://raw.githubusercontent.com/snakers4/silero-vad/"
        "5cd7945676eb32225748052e2e6a0580e4686a08/src/silero_vad/data/silero_vad.onnx",
        2327524,
        "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3",
    ),
)
LOCAL: tuple[LocalSpeechModel, ...] = (
    NEMOTRON_MULTILINGUAL,
    PARAKEET_V3,
    PARAKEET_V2,
    NEMOTRON_ENGLISH,
)
# Every model a local feature downloads: a stopped download of any of them is gone on from.
LOCAL_MODELS: tuple[LocalModel, ...] = (*LOCAL, VOICE_DETECTOR, SPEAKER_LABELS)

DEEPGRAM = SpeechProvider(
    "deepgram",
    "Deepgram",
    "DEEPGRAM_API_KEY",
    "https://console.deepgram.com/",
    ("nova-3", "nova-2", "flux"),
)
OPENAI = SpeechProvider(
    "openai",
    "OpenAI",
    "OPENAI_API_KEY",
    "https://platform.openai.com/api-keys",
    ("gpt-transcribe", "gpt-4o-transcribe", "gpt-4o-mini-transcribe", "whisper-1"),
)
GROQ = SpeechProvider(
    "groq",
    "Groq",
    "GROQ_API_KEY",
    "https://console.groq.com/keys",
    ("whisper-large-v3-turbo", "whisper-large-v3"),
)
ELEVENLABS = SpeechProvider(
    "elevenlabs",
    "ElevenLabs",
    "ELEVENLABS_API_KEY",
    "https://elevenlabs.io/app/settings/api-keys",
    ("scribe_v3", "scribe_v2", "scribe_v1"),
)
ASSEMBLYAI = SpeechProvider(
    "assemblyai",
    "AssemblyAI",
    "ASSEMBLYAI_API_KEY",
    "https://www.assemblyai.com/dashboard",
    ("universal-3-6-pro", "universal-2"),
)
MISTRAL = SpeechProvider(
    "mistral",
    "Mistral",
    "MISTRAL_API_KEY",
    "https://console.mistral.ai/api-keys",
    ("voxtral-mini-transcribe-3", "voxtral-mini-latest"),
)
GEMINI = SpeechProvider(
    "gemini",
    "Google Gemini",
    "GEMINI_API_KEY",
    "https://aistudio.google.com/apikey",
    ("gemini-3.5-transcribe", "gemini-2.5-flash"),
)

DEEPGRAM_NOVA_3 = CloudModel("deepgram-nova-3", "Nova-3", DEEPGRAM, "nova-3")
OPENAI_TRANSCRIBE = CloudModel("openai-gpt-transcribe", "GPT Transcribe", OPENAI, "gpt-transcribe")
GROQ_WHISPER = CloudModel(
    "groq-whisper-large-v3-turbo", "Whisper Large v3 Turbo", GROQ, "whisper-large-v3-turbo"
)
ELEVENLABS_SCRIBE = CloudModel("elevenlabs-scribe-v3", "Scribe v3", ELEVENLABS, "scribe_v3")
ASSEMBLYAI_UNIVERSAL = CloudModel(
    "assemblyai-universal-3-6-pro", "Universal-3.6 Pro", ASSEMBLYAI, "universal-3-6-pro"
)
MISTRAL_VOXTRAL = CloudModel(
    "mistral-voxtral-mini-transcribe-3",
    "Voxtral Mini Transcribe 3",
    MISTRAL,
    "voxtral-mini-transcribe-3",
)
GEMINI_TRANSCRIBE = CloudModel(
    "gemini-3.5-transcribe", "Gemini 3.5 Transcribe", GEMINI, "gemini-3.5-transcribe"
)

CLOUD: tuple[CloudModel, ...] = (
    DEEPGRAM_NOVA_3,
    OPENAI_TRANSCRIBE,
    GROQ_WHISPER,
    ELEVENLABS_SCRIBE,
    ASSEMBLYAI_UNIVERSAL,
    MISTRAL_VOXTRAL,
    GEMINI_TRANSCRIBE,
)
# What the user may listen with, the default first.
CHOICES: tuple[SpeechModel, ...] = (*LOCAL, *CLOUD)
DEFAULT: SpeechModel = CHOICES[0]


def runtime_supported(system: str | None = None, machine: str | None = None) -> bool:
    """Whether Atlas ships a pinned local speech runtime for this OS and CPU architecture."""
    os_name = (system or platform.system()).lower().replace("darwin", "macos")
    arch = (
        (machine or platform.machine())
        .lower()
        .replace("arm64", "aarch64")
        .replace("amd64", "x86_64")
    )
    return (os_name, arch) in RUNTIMES


def for_provider(provider_id: ProviderId, model_name: str | None = None) -> CloudModel:
    """Resolve `model_name` under `provider_id`, returning the built-in default when blank or
    equal to the provider's default model id."""
    default = next(model for model in CLOUD if model.provider.id == provider_id)
    if model_name is None:
        return default
    clean = model_name.strip()
    if not clean or clean == default.model:
        return default
    return CloudModel(f"{provider_id}:{clean}", clean, default.provider, clean)


def choice(model_id: str) -> SpeechModel | None:
    if model_id == "openai-transcribe":
        return OPENAI_TRANSCRIBE
    found = next((model for model in CHOICES if model.id == model_id), None)
    if found is not None:
        return found
    if ":" in model_id:
        provider_part, model_part = model_id.split(":", 1)
        clean = model_part.strip()
        if clean:
            default = next((m for m in CLOUD if m.provider.id == provider_part), None)
            if default is not None:
                return for_provider(default.provider.id, clean)
    return None
