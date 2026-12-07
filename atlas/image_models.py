"""The image models Atlas can make pictures with, each declared once: a cloud provider's model,
reached with the user's own key, which the key file (or the engine's environment) holds under the
provider's name (`provider_keys`). config.yaml's `image_model:` names one of `CHOICES` by its id;
Settings › Image lists them in order. A new one is one `ImageModel` here and its provider's request
in `integrations.image_providers`
(docs/adr/2026-11-02-atlas-makes-pictures-with-openais-image-model.md)."""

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
type ProviderId = Literal["openai"]


@dataclass(frozen=True)
class ImageProvider:
    """A company that makes pictures on its own servers with the user's key, which the key file
    (or the engine's environment) holds under `key`; `keys_at` is where the user makes one."""

    id: ProviderId
    name: str
    key: str
    keys_at: str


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


type Price = TokenPrice


@dataclass(frozen=True)
class ImageModel:
    """One of `provider`'s models, `model` being the provider's own id for it, at its list
    `price` (`read` is the date it was read). `references` is the most pictures one call makes
    a picture from (0: none); `cannot` says in the user's words what it can't do, for its card."""

    id: str
    name: str
    provider: ImageProvider
    model: str
    price: Price
    read: str
    references: int
    ratios: tuple[Ratio, ...] = RATIOS
    cannot: str = ""

    @property
    def key(self) -> str:
        return self.provider.key


OPENAI = ImageProvider("openai", "OpenAI", "OPENAI_API_KEY", "https://platform.openai.com/api-keys")

# developers.openai.com/api/docs/pricing. A model has no text output rate listed; any output
# token is billed here at the picture rate.
GPT_IMAGE_2 = ImageModel(
    "openai-gpt-image-2",
    "GPT Image 2",
    OPENAI,
    "gpt-image-2",
    TokenPrice(Decimal("5.00"), Decimal("8.00"), Decimal("30.00")),
    read="2026-11-02",
    references=16,
)

CHOICES: tuple[ImageModel, ...] = (GPT_IMAGE_2,)
# The one used where config.yaml chooses none but its key is there, as before Settings › Image.
UNCHOSEN: ImageModel = GPT_IMAGE_2


def choice(model_id: str) -> ImageModel | None:
    """The model `model_id` names among `CHOICES`; None for an id Atlas doesn't know."""
    return next((model for model in CHOICES if model.id == model_id), None)


def chosen() -> ImageModel | None:
    """The model config.yaml's `image_model:` names; None when it names none Atlas knows."""
    named = config.setting("image_model")
    if named is None:
        return None
    model = choice(str(named))
    if model is None:
        logger.warning("image_model %r is no model Atlas knows", named)
    return model


def in_use() -> ImageModel | None:
    """The model pictures are made with now: the chosen one while its key is there; with none
    chosen, `UNCHOSEN` while its key is there; else None, and Atlas makes no pictures."""
    model = chosen() or UNCHOSEN
    return model if provider_keys.value(model.key) else None
