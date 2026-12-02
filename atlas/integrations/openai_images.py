"""OpenAI's Images API, which makes the pictures `image_generate` publishes: one PNG from a
description, or from the description and reference pictures, on models.yaml's `images.model` with
the server's OpenAI key, and what it cost at that model's list price
(docs/adr/2026-11-02-atlas-makes-pictures-with-openais-image-model.md)."""

import base64
import binascii
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import cast

import httpx2
import openai
from openai import AsyncOpenAI
from openai.types.images_response import ImagesResponse, Usage

from atlas import config

# The aspect ratios Grok Bot's GenerateImage takes, each as a size OpenAI's GPT image models make:
# both sides multiples of 16, within the model's pixel limits.
SIZES: Mapping[str, str] = {
    "1:1": "1024x1024",
    "4:3": "1536x1152",
    "3:4": "1152x1536",
    "16:9": "1536x864",
    "9:16": "864x1536",
}
# The most pictures one call takes as references, and the most bytes each may be (OpenAI's limits).
MOST_REFERENCES = 16
MOST_REFERENCE_BYTES = 50 * 1024 * 1024
REFERENCE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})

_TOKENS_PER_RATE = 1_000_000
# A picture takes a few minutes at most.
_WAIT_SECONDS = 300.0
# What a call is reserved at before it is sent: every character of the description a text token,
# and at most this many tokens a reference picture and for the picture made. The usage OpenAI
# reports settles it.
_MOST_TOKENS_A_REFERENCE = 6_000
_MOST_TOKENS_MADE = 10_000


@dataclass(frozen=True)
class Price:
    """A GPT image model's list price in USD per 1M tokens: text and pictures in, the picture out.
    Cached input is billed here at the full rate, so a cost is never less than what is charged."""

    text_in: Decimal
    picture_in: Decimal
    picture_out: Decimal

    def cost(self, *, text_in: int, picture_in: int, picture_out: int) -> float:
        total = (
            text_in * self.text_in + picture_in * self.picture_in + picture_out * self.picture_out
        )
        return float(total / _TOKENS_PER_RATE)


# OpenAI's list prices, read 2026-11-02 (developers.openai.com/api/docs/pricing). A model has no
# text output rate listed; any output token is billed here at the picture rate.
PRICES: Mapping[str, Price] = {
    "gpt-image-2": Price(Decimal("5.00"), Decimal("8.00"), Decimal("30.00")),
}


@dataclass(frozen=True)
class Reference:
    """A picture the new one is made from: its name, media type and bytes."""

    name: str
    media_type: str
    content: bytes


@dataclass(frozen=True)
class Made:
    """The picture OpenAI made, as PNG bytes, and its cost; None when OpenAI reported no usage.
    `tokens_in` and `tokens_out` are the tokens it reported, text and pictures together."""

    content: bytes
    cost_usd: float | None
    tokens_in: int = 0
    tokens_out: int = 0


class NotMade(Exception):
    """OpenAI made no picture; the message says why in the user's words. `cost_usd` is 0 when it
    answered with a refusal or an error (nothing is billed) and None when no answer came.
    `status` is OpenAI's HTTP status (None when no answer came) and `detail` its own words, or
    the error, for the developer's log."""

    def __init__(
        self,
        message: str,
        cost_usd: float | None,
        *,
        status: int | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.cost_usd = cost_usd
        self.status = status
        self.detail = detail or message


def http_client() -> httpx2.AsyncClient:
    """The HTTP client the SDK sends through; tests replace it with a fake Images API."""
    return httpx2.AsyncClient(timeout=_WAIT_SECONDS)


def images_configured() -> bool:
    """Whether pictures are offered: the server holds OpenAI's key and models.yaml names a model
    with a price here."""
    return config.secret(config.API_KEYS["openai"]) is not None and config.image_model() in PRICES


def most_cost(description: str, references: int) -> float:
    """The most one call can cost, reserved before it is sent."""
    return _price().cost(
        text_in=len(description),
        picture_in=references * _MOST_TOKENS_A_REFERENCE,
        picture_out=_MOST_TOKENS_MADE,
    )


async def make(description: str, size: str, references: Sequence[Reference] = ()) -> Made:
    """One picture of `size` from `description`, made from `references` when there are any.
    Raises NotMade when OpenAI makes none."""
    model = config.image_model()
    key = config.secret(config.API_KEYS["openai"])
    if model is None or key is None:
        raise NotMade("Atlas can't make pictures here: OpenAI isn't set up on the server.", 0.0)
    # Never retried by the SDK: a second try would be a second charge the reservation didn't hold.
    client = AsyncOpenAI(api_key=key, http_client=http_client(), max_retries=0)
    try:
        if references:
            answer = await client.images.edit(
                model=model,
                prompt=description,
                size=size,
                image=[(each.name, each.content, each.media_type) for each in references],
                output_format="png",
            )
        else:
            answer = await client.images.generate(
                model=model, prompt=description, size=size, output_format="png"
            )
    except openai.APIStatusError as error:
        raise NotMade(
            f"OpenAI didn't make the picture: {_reason(error)}",
            0.0,
            status=error.status_code,
            detail=_reason(error),
        ) from error
    except openai.APIError as error:
        raise NotMade(
            "OpenAI didn't answer, so no picture was made.",
            None,
            detail=f"{type(error).__name__}: {error}",
        ) from error
    finally:
        await client.close()
    usage = answer.usage
    return Made(
        _picture(answer),
        _cost(usage),
        usage.input_tokens if usage else 0,
        usage.output_tokens if usage else 0,
    )


def _price() -> Price:
    model = config.image_model()
    price = PRICES.get(model or "")
    if price is None:
        raise ValueError(f"No list price for image model {model!r}: add it to PRICES.")
    return price


def _picture(answer: ImagesResponse) -> bytes:
    encoded = answer.data[0].b64_json if answer.data else None
    try:
        content = base64.b64decode(encoded or "", validate=True)
    except binascii.Error as error:
        raise NotMade("OpenAI's answer held no picture.", None, status=200) from error
    if not content:
        raise NotMade("OpenAI's answer held no picture.", None, status=200)
    return content


def _cost(usage: Usage | None) -> float | None:
    if usage is None:
        return None
    return _price().cost(
        text_in=usage.input_tokens_details.text_tokens,
        picture_in=usage.input_tokens_details.image_tokens,
        picture_out=usage.output_tokens,
    )


def _reason(error: openai.APIStatusError) -> str:
    body = error.body
    message = cast(dict[str, object], body).get("message") if isinstance(body, dict) else None
    return message if isinstance(message, str) and message else f"error {error.status_code}"
