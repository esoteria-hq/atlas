"""The image providers' APIs, which make the pictures `image_generate` publishes: one picture from a
description, or from the description and reference pictures, on the user's key, and what it cost
(the provider's own figure where its answer gives one, else the model's list price in
`image_models`); and the check Settings › Image runs on a pasted key (`check_key`), the cheapest
request each provider documents that makes no picture. Each provider is one entry of `_PROVIDERS`,
its requests and answers as its docs describe them, read 2026-12-07. The key never appears in a
message or a log line (docs/adr/2026-12-07-the-user-picks-who-makes-atlass-pictures.md)."""

import asyncio
import base64
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

import httpx2

from atlas.image_models import (
    ImageModel,
    ImageProvider,
    Ratio,
)

logger = logging.getLogger(__name__)

# A picture takes a few minutes at most.
_WAIT_SECONDS = 300.0
# A key's check is one small read.
_CHECK_SECONDS = 30.0
# How often a provider that makes a picture in the background (Black Forest Labs) is asked again.
POLL_SECONDS = 1.0
wait: Callable[[float], Awaitable[None]] = asyncio.sleep  # noqa: TID251 - a default tests replace

REFERENCE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})
MOST_REFERENCE_BYTES = 50 * 1024 * 1024


@dataclass(frozen=True)
class Reference:
    """A picture the new one is made from: its name, media type and bytes."""

    name: str
    media_type: str
    content: bytes

    def data_url(self) -> str:
        return f"data:{self.media_type};base64,{base64.b64encode(self.content).decode()}"


@dataclass(frozen=True)
class Made:
    """The picture a provider made, its bytes and media type, and its cost; None when neither
    its answer nor a list price costs it. `tokens_in` and `tokens_out` are the tokens it
    reported, for a provider that bills by them."""

    content: bytes
    media_type: str
    cost_usd: float | None
    tokens_in: int = 0
    tokens_out: int = 0


class NotMade(Exception):
    """The provider made no picture; the message says why in the user's words. `cost_usd` is 0
    when it answered with a refusal or an error (nothing is billed) and None when whether it
    billed is unknown (no answer came, or it stopped after it began). `status` is its HTTP status
    (None when no answer came) and `detail` its own words, or the error, for the developer's
    log."""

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


@dataclass(frozen=True)
class KeyCheck:
    """Whether a key worked, and what to tell the user about it in a sentence."""

    works: bool
    said: str


def http_client(timeout: float = _WAIT_SECONDS) -> httpx2.AsyncClient:
    """The HTTP client every provider's call goes through; tests replace it with fake APIs."""
    return httpx2.AsyncClient(timeout=timeout)


async def make(
    model: ImageModel,
    key: str,
    description: str,
    ratio: Ratio,
    references: Sequence[Reference] = (),
) -> Made:
    """One picture of `ratio` from `description` by `model` on `key`, made from `references` when
    there are any. Never tried twice: a second try would be a second charge the reservation didn't
    hold. Raises NotMade when the provider makes none."""
    raise NotImplementedError


async def check_key(provider: ImageProvider, key: str) -> KeyCheck:
    """Whether `provider` takes `key`, by the cheapest request it documents that makes no picture,
    said plainly for Settings."""
    raise NotImplementedError
