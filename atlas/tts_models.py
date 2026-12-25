"""Text-to-speech models and voices Atlas speaks voice memos with: the built-in local Kokoro-82M
ONNX model (free, private, cross-platform CPU), an optional OpenAI-compatible local TTS server
(such as Voicebox or Qwen3-TTS), and cloud Deepgram Aura-2. A leaf: imports nothing of Atlas."""

from dataclasses import dataclass
from typing import Literal

type TtsAccent = Literal["us", "gb"]
type TtsBackendId = Literal["kokoro-82m-onnx", "tts-server", "deepgram-aura-2"]


@dataclass(frozen=True)
class PinnedTtsFile:
    """A file Atlas downloads for local speech synthesis, kept only on exact size and SHA-256."""

    name: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class TtsVoice:
    """One selectable voice for speaking Atlas's voice memos."""

    id: str
    name: str
    note: str
    accent: TtsAccent | None = None


@dataclass(frozen=True)
class LocalTtsModel:
    """A quantized ONNX text-to-speech model Atlas runs locally via ONNX Runtime."""

    id: str
    name: str
    summary: str
    weights: PinnedTtsFile
    voices_file: PinnedTtsFile
    lexicons: tuple[PinnedTtsFile, ...]
    voices: tuple[TtsVoice, ...]
    earlier_weights: PinnedTtsFile | None = None
    """What an earlier Atlas downloaded as `weights`: spoken from until `weights` arrives."""

    @property
    def files(self) -> tuple[PinnedTtsFile, ...]:
        return (self.weights, self.voices_file, *self.lexicons)

    @property
    def total_bytes(self) -> int:
        return sum(item.size for item in self.files)


@dataclass(frozen=True)
class CloudTtsModel:
    """A cloud text-to-speech provider reached with the user's own API key."""

    id: str
    name: str
    provider_id: Literal["deepgram"]
    key: str
    voices: tuple[TtsVoice, ...]


@dataclass(frozen=True)
class TtsServerConfig:
    """An optional OpenAI-compatible local TTS server (such as Voicebox or Qwen3-TTS)."""

    address: str
    model: str
    voice: str


@dataclass(frozen=True)
class LocalTtsChoice:
    """Resolved choice: speak voice memos locally with a pinned ONNX model."""

    model: LocalTtsModel
    voice: str

    @property
    def backend_id(self) -> TtsBackendId:
        return "kokoro-82m-onnx"


@dataclass(frozen=True)
class ServerTtsChoice:
    """Resolved choice: speak voice memos through a user-configured local TTS server."""

    address: str
    model: str
    voice: str

    @property
    def backend_id(self) -> TtsBackendId:
        return "tts-server"


@dataclass(frozen=True)
class DeepgramTtsChoice:
    """Resolved choice: speak voice memos through Deepgram's Aura-2 Speak API."""

    voice: str

    @property
    def backend_id(self) -> TtsBackendId:
        return "deepgram-aura-2"


type TtsChoice = LocalTtsChoice | ServerTtsChoice | DeepgramTtsChoice

_KOKORO_RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
_MISAKI_DATA = (
    "https://raw.githubusercontent.com/hexgrad/misaki/"
    "fba1236595f2d2bf21d414ba6e57d25256afada3/misaki/data"
)

KOKORO_VOICES: tuple[TtsVoice, ...] = (
    TtsVoice("af_heart", "Heart", "Warm, natural · US English", "us"),
    TtsVoice("af_bella", "Bella", "Clear, expressive · US English", "us"),
    TtsVoice("af_nova", "Nova", "Bright, crisp · US English", "us"),
    TtsVoice("af_sarah", "Sarah", "Calm, composed · US English", "us"),
    TtsVoice("am_michael", "Michael", "Steady, clear · US English", "us"),
    TtsVoice("am_adam", "Adam", "Confident, deep · US English", "us"),
    TtsVoice("bf_emma", "Emma", "Warm, polished · UK English", "gb"),
    TtsVoice("bm_george", "George", "Calm, measured · UK English", "gb"),
)

DEFAULT_LOCAL_VOICE = KOKORO_VOICES[0].id

KOKORO_82M = LocalTtsModel(
    id="kokoro-82m-onnx",
    name="Kokoro 82M",
    summary="Free · Private · English (US & UK)",
    weights=PinnedTtsFile(
        "kokoro-v1.0.fp16.onnx",
        f"{_KOKORO_RELEASE}/kokoro-v1.0.fp16.onnx",
        177464787,
        "c1610a859f3bdea01107e73e50100685af38fff88f5cd8e5c56df109ec880204",
    ),
    earlier_weights=PinnedTtsFile(
        "kokoro-v1.0.int8.onnx",
        f"{_KOKORO_RELEASE}/kokoro-v1.0.int8.onnx",
        92361271,
        "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
    ),
    voices_file=PinnedTtsFile(
        "voices-v1.0.bin",
        f"{_KOKORO_RELEASE}/voices-v1.0.bin",
        28214398,
        "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
    ),
    lexicons=(
        PinnedTtsFile(
            "us_gold.json",
            f"{_MISAKI_DATA}/us_gold.json",
            3000469,
            "dc414872a49a28ae6c141463d502fd945f3b2fde040484fdc47d00cc4612686f",
        ),
        PinnedTtsFile(
            "us_silver.json",
            f"{_MISAKI_DATA}/us_silver.json",
            3099517,
            "de8f67be911bb6c659187b4a65fd966b6a30e56350e0f790d763210b053ac475",
        ),
        PinnedTtsFile(
            "gb_gold.json",
            f"{_MISAKI_DATA}/gb_gold.json",
            2838552,
            "29e62f4b60261c88f7f3c2c7811ca3825978948090b72d2b27d565b729282f71",
        ),
        PinnedTtsFile(
            "gb_silver.json",
            f"{_MISAKI_DATA}/gb_silver.json",
            3663898,
            "48131e2d92ccc41655f4543e87e0f938e71463eb5a54be7f0693bb712ebb6bce",
        ),
    ),
    voices=KOKORO_VOICES,
)

DEEPGRAM_VOICES: tuple[TtsVoice, ...] = (
    TtsVoice("aura-2-thalia-en", "Thalia", "Clear, warm · English"),
    TtsVoice("aura-2-andromeda-en", "Andromeda", "Expressive, casual · English"),
    TtsVoice("aura-2-helena-en", "Helena", "Calm, professional · English"),
    TtsVoice("aura-2-apollo-en", "Apollo", "Confident, casual · English"),
    TtsVoice("aura-2-arcas-en", "Arcas", "Natural, smooth · English"),
    TtsVoice("aura-2-orion-en", "Orion", "Approachable, calm · English"),
)

DEFAULT_DEEPGRAM_VOICE = DEEPGRAM_VOICES[0].id

DEEPGRAM_AURA_2 = CloudTtsModel(
    id="deepgram-aura-2",
    name="Deepgram Aura-2",
    provider_id="deepgram",
    key="DEEPGRAM_API_KEY",
    voices=DEEPGRAM_VOICES,
)

SERVER_ID: TtsBackendId = "tts-server"
SERVER_KEY_NAME = "TTS_SERVER_API_KEY"
SERVER_DEFAULT_ADDRESS = "http://localhost:8000"
SERVER_DEFAULT_MODEL = "tts-1"
SERVER_DEFAULT_VOICE = "alloy"
SERVER_MODELS: tuple[str, ...] = ("tts-1", "qwen3-tts", "kokoro")

LOCAL: tuple[LocalTtsModel, ...] = (KOKORO_82M,)
DEFAULT_LOCAL: LocalTtsModel = KOKORO_82M

_LOCAL_VOICE_MAP: dict[str, TtsVoice] = {voice.id: voice for voice in KOKORO_VOICES}
_DEEPGRAM_VOICE_MAP: dict[str, TtsVoice] = {voice.id: voice for voice in DEEPGRAM_VOICES}


def local_model(model_id: str) -> LocalTtsModel | None:
    """Return the built-in local TTS model matching `model_id`, or None."""
    return next((model for model in LOCAL if model.id == model_id), None)


def local_voice(voice_id: str) -> TtsVoice | None:
    """Return the Kokoro voice matching `voice_id`, or None."""
    return _LOCAL_VOICE_MAP.get(voice_id)


def deepgram_voice(voice_id: str) -> TtsVoice | None:
    """Return the Deepgram Aura-2 voice matching `voice_id`, or None."""
    return _DEEPGRAM_VOICE_MAP.get(voice_id)


def is_known_backend(backend_id: str) -> bool:
    """Whether `backend_id` is a valid TTS backend identifier."""
    return backend_id in (KOKORO_82M.id, SERVER_ID, DEEPGRAM_AURA_2.id)
