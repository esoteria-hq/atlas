"""The image models Atlas can make pictures with, each declared once: a cloud provider's model,
reached with the user's own key, which the key file (or the engine's environment) holds under the
provider's name (`provider_keys`). config.yaml's `image_model:` names one of `CHOICES` by its id;
Settings › Image lists them in order. A new one is one `ImageModel` here and its provider's request
in `integrations.image_providers`
(docs/adr/2026-12-07-the-user-picks-who-makes-atlass-pictures.md)."""

import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from atlas import config, provider_keys

logger = logging.getLogger(__name__)

# The shapes GenerateImage takes, square first.
type Ratio = Literal["1:1", "4:3", "3:4", "16:9", "9:16"]
RATIOS: tuple[Ratio, ...] = ("1:1", "4:3", "3:4", "16:9", "9:16")

# The companies the user may bring a key to for pictures, by the id Atlas knows each by.
type ProviderId = Literal["openai", "gemini", "xai", "bfl", "openrouter"]


@dataclass(frozen=True)
class ImageProvider:
    """A company that makes pictures on its own servers with the user's key, which the key file
    (or the engine's environment) holds under `key`; `keys_at` is where the user makes one, and
    `credit_at` where they add the credit it spends."""

    id: ProviderId
    name: str
    key: str
    keys_at: str
    models: tuple[str, ...] = ()
    credit_at: str = ""


_PER_MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class TokenPrice:
    """A list price in USD per 1M tokens: text and pictures in, the picture out. Cached input is
    billed here at the full rate, so a cost is never less than what is charged."""

    text_in: Decimal
    picture_in: Decimal
    picture_out: Decimal

    def cost(self, *, text_in: int, picture_in: int, picture_out: int) -> float:
        total = (
            text_in * self.text_in + picture_in * self.picture_in + picture_out * self.picture_out
        )
        return float(total / _PER_MILLION)


@dataclass(frozen=True)
class PicturePrice:
    """A list price in USD for one picture of about a megapixel, and for each reference picture
    it is made from."""

    picture: Decimal
    reference: Decimal = Decimal(0)

    def cost(self, references: int) -> float:
        return float(self.picture + references * self.reference)


type Price = TokenPrice | PicturePrice


@dataclass(frozen=True)
class ImageModel:
    """One of `provider`'s models, `model` being the provider's own id for it, at its list
    `price` (`read` is the date it was read); each makes every one of `RATIOS`. `references` is
    the most pictures one call makes a picture from. `cannot` says in the user's words what it
    can't do or asks first, for its card."""

    id: str
    name: str
    provider: ImageProvider
    model: str
    price: Price
    read: str
    references: int
    cannot: str = ""

    @property
    def key(self) -> str:
        return self.provider.key


OPENAI = ImageProvider(
    "openai",
    "OpenAI",
    "OPENAI_API_KEY",
    "https://platform.openai.com/api-keys",
    ("gpt-image-2", "gpt-image-1", "gpt-image-1-mini", "dall-e-3"),
)
GEMINI = ImageProvider(
    "gemini",
    "Google Gemini",
    "GEMINI_API_KEY",
    "https://aistudio.google.com/apikey",
    ("gemini-nano-banana-2.1", "gemini-2.5-flash-image", "imagen-4.0-generate-001"),
)
XAI = ImageProvider(
    "xai",
    "xAI",
    "XAI_API_KEY",
    "https://console.x.ai",
    ("grok-imagine-image-2.0", "grok-2-image"),
)
BFL = ImageProvider(
    "bfl",
    "Black Forest Labs",
    "BFL_API_KEY",
    "https://dashboard.bfl.ai",
    ("flux-3.1-image", "flux-pro-1.1", "flux-kontext-pro"),
)
OPENROUTER = ImageProvider(
    "openrouter",
    "OpenRouter",
    "OPENROUTER_API_KEY",
    "https://openrouter.ai/settings/keys",
    (
        "google/gemini-nano-banana-2.1",
        "openai/gpt-image-1",
        "black-forest-labs/flux.2-pro",
    ),
    credit_at="https://openrouter.ai/settings/credits",
)

# developers.openai.com/api/docs/pricing. A model has no text output rate listed; any output
# token is billed here at the picture rate.
GPT_IMAGE_2 = ImageModel(
    "openai-gpt-image-2",
    "GPT Image 2",
    OPENAI,
    "gpt-image-2",
    TokenPrice(Decimal("5.00"), Decimal("8.00"), Decimal("30.00")),
    read="2026-12-07",
    references=16,
    cannot="OpenAI may ask you to verify your organization before it makes pictures.",
)
# aistudio.google.com/docs/pricing: $0.0336 a 1K picture; a reference of about 1,032 tokens at
# $1.50 per 1M input tokens is about $0.0016.
NANO_BANANA = ImageModel(
    "gemini-nano-banana-2.1",
    "Nano Banana 2.1",
    GEMINI,
    "gemini-nano-banana-2.1",
    PicturePrice(Decimal("0.0336"), Decimal("0.0016")),
    read="2026-12-07",
    references=14,
    cannot="Needs billing turned on in Google's AI Studio. Every picture carries Google's "
    "SynthID watermark.",
)
# docs.grok.com/developers/pricing and the 2026-11-02 migration notice: $0.04 a 1K picture at low
# quality, $0.01 more for each picture it is made from.
GROK_IMAGINE = ImageModel(
    "xai-grok-imagine-image-2.0",
    "Grok Imagine 2.0",
    XAI,
    "grok-imagine-image-2.0",
    PicturePrice(Decimal("0.04"), Decimal("0.01")),
    read="2026-12-07",
    references=5,
    cannot="Makes JPEG pictures, from at most 5 reference pictures.",
)
# bfl.ai/pricing: $0.03 a 1 MP picture in quality mode, the same made from references (half price
# 2026-12-03 to 12-17, then a quarter off to 12-31; each call's answer says its own cost).
FLUX_3_1 = ImageModel(
    "bfl-flux-3.1-image",
    "FLUX 3.1",
    BFL,
    "flux-3.1-image",
    PicturePrice(Decimal("0.03")),
    read="2026-12-07",
    references=10,
    cannot="Needs prepaid credits on your Black Forest Labs account.",
)
# openrouter.ai/api/v1/images/models: Google's model at Google's price; each answer says what
# OpenRouter charged.
OPENROUTER_NANO_BANANA = ImageModel(
    "openrouter-gemini-nano-banana-2.1",
    "Nano Banana 2.1",
    OPENROUTER,
    "google/gemini-nano-banana-2.1",
    PicturePrice(Decimal("0.0336"), Decimal("0.0016")),
    read="2026-12-07",
    references=14,
    cannot="Needs credits on your OpenRouter account.",
)

CHOICES: tuple[ImageModel, ...] = (
    GPT_IMAGE_2,
    NANO_BANANA,
    GROK_IMAGINE,
    FLUX_3_1,
    OPENROUTER_NANO_BANANA,
)
# The most reference pictures any of them makes a picture from.
MOST_REFERENCES = max(model.references for model in CHOICES)
# The one used where config.yaml chooses none but its key is there, as before Settings › Image.
UNCHOSEN: ImageModel = GPT_IMAGE_2


# The model the user's ChatGPT plan makes pictures with, through their own Codex, and the most
# pictures it makes one from (docs/adr/2026-12-22-a-chatgpt-plan-makes-its-own-pictures.md).
PLAN_MODEL = "gpt-image-2"
PLAN_REFERENCES = 5


class PlanPictureFailed(Exception):
    """The user's ChatGPT plan made no picture; the message says why, in the user's words."""


class PlanHasNoPictures(PlanPictureFailed):
    """The user's ChatGPT plan makes no pictures at all, so making one needs an image model."""


def for_provider(provider_id: ProviderId, model_name: str | None = None) -> ImageModel:
    """Resolve `model_name` under `provider_id`, returning the built-in default when blank or
    equal to the provider's default model id."""
    default = of_provider(provider_id)
    if model_name is None:
        return default
    clean = model_name.strip()
    if not clean or clean == default.model:
        return default
    return ImageModel(
        id=f"{provider_id}:{clean}",
        name=clean,
        provider=default.provider,
        model=clean,
        price=default.price,
        read=default.read,
        references=default.references,
        cannot=default.cannot,
    )


def price_said(model: ImageModel) -> str:
    """What a picture costs at the model's list price, for the user: "about 3¢ a picture"; "" for
    one priced by what it reads and draws."""
    if not isinstance(model.price, PicturePrice):
        return ""
    cents = round(model.price.picture * 100)
    return f"about {cents}¢ a picture" if cents else "less than 1¢ a picture"


def pictures_for(model: ImageModel, usd: int) -> int | None:
    """How many pictures `usd` buys at the model's list price, to the nearest ten."""
    if not isinstance(model.price, PicturePrice):
        return None
    return round(usd / model.price.picture / 10) * 10


def choice(model_id: str) -> ImageModel | None:
    """The model `model_id` names among `CHOICES`, or a `<provider>:<model>` override."""
    found = next((model for model in CHOICES if model.id == model_id), None)
    if found is not None:
        return found
    if ":" in model_id:
        provider_part, model_part = model_id.split(":", 1)
        clean = model_part.strip()
        if clean:
            default = next((m for m in CHOICES if m.provider.id == provider_part), None)
            if default is not None:
                return for_provider(default.provider.id, clean)
    return None


def of_provider(provider_id: ProviderId) -> ImageModel:
    """The model Atlas makes pictures with at the provider `provider_id` names."""
    return next(model for model in CHOICES if model.provider.id == provider_id)


def chosen() -> ImageModel | None:
    """The model config.yaml's `image_model:` names; None when it names none Atlas knows."""
    named = config.setting("image_model")
    if named is None:
        return None
    model = choice(str(named))
    if model is None:
        logger.warning("image_model %r is no model Atlas knows", named)
    return model


def choose(model: ImageModel) -> None:
    """Make pictures with `model` from now on."""
    config.save_value("image_model", model.id)


def forget() -> None:
    """Choose no model: pictures go back to `UNCHOSEN` while its key is there."""
    if config.setting("image_model") is not None:
        config.save_line("image_model", "null")


def in_use() -> ImageModel | None:
    """The model pictures are made with now: the chosen one while its key is there; with none
    chosen, `UNCHOSEN` while its key is there; else None, and Atlas makes no pictures."""
    model = chosen() or UNCHOSEN
    return model if provider_keys.value(model.key) else None
