"""The speech models Atlas can use, each declared once: the local ones it downloads and runs on
this computer through the pinned NeMo-Speech.cpp runtime, and the cloud ones it reaches with the
user's own key. config.yaml's `voice: speech_model:` names one of `CHOICES` by its id
(`config_voice.speech_model`); `local_models` downloads and checks the pins. A new local model is
one `LocalModel` here, and one of `CHOICES` when the user may listen with it."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Pinned:
    """A file Atlas downloads, kept only when it has exactly this size and SHA-256."""

    name: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class LocalModel:
    """A model the runtime runs on this computer; `weights` is the file its `--model` names."""

    id: str
    name: str
    weights: Pinned


@dataclass(frozen=True)
class CloudModel:
    """A service that hears the user's speech on its own servers, with the key `key` names in
    the engine's environment."""

    id: str
    name: str
    key: str


type SpeechModel = LocalModel | CloudModel

RUNTIME_VERSION = "0.3.1"
# NVIDIA's CPU builds of NeMo-Speech.cpp, by (system, machine): each archive's size and SHA-256.
RUNTIMES: dict[tuple[str, str], tuple[int, str]] = {
    ("linux", "x86_64"): (
        9620111,
        "3613e32436ed8a760b6faafdb70121c53fe2a39341df33182fd946685d712e68",
    ),
    ("linux", "aarch64"): (
        9075313,
        "8d419001d733b0bda8611b38be3f4db13df2efe01d7f56c9be75f140877afdb5",
    ),
    ("macos", "x86_64"): (
        7754922,
        "4cbb90da580458391f768f4f3c4cb3650b0e5837972f06a84e231923577bbc1a",
    ),
    ("macos", "aarch64"): (
        6907071,
        "d829fedaf29a397c7ce2ff86761c465323efdeab1c61851e2b249cf8e8f85122",
    ),
}

PARAKEET_V3 = LocalModel(
    "parakeet-tdt-0.6b-v3",
    "Parakeet v3",
    Pinned(
        "parakeet-tdt-0.6b-v3.q8_0.gguf",
        "https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3/resolve/"
        "541d1f99c6b0c3cd0b11a95167540bb8edefd82b/parakeet-tdt-0.6b-v3.q8_0.gguf",
        713975456,
        "e3880d0aaaaf2c308ea2c35016b2b895c423eb3fda924c1b463d1c19b7f4d32e",
    ),
)
# Who spoke when, for a meeting's recording: never a choice to listen with.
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
DEEPGRAM_NOVA_3 = CloudModel("deepgram-nova-3", "Deepgram Nova-3", "DEEPGRAM_API_KEY")

# What the user may listen with, the default first.
CHOICES: tuple[SpeechModel, ...] = (PARAKEET_V3, DEEPGRAM_NOVA_3)
DEFAULT: SpeechModel = CHOICES[0]


def choice(model_id: str) -> SpeechModel | None:
    """The model `model_id` names among `CHOICES`; None for an id Atlas doesn't know."""
    return next((model for model in CHOICES if model.id == model_id), None)
