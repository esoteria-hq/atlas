"""The image providers' APIs, which make the pictures `image_generate` publishes: one picture from a
description, or from the description and reference pictures, on the user's key, and what it cost
(the provider's own figure where its answer gives one, else the model's list price in
`image_models`); and the check Settings › Image runs on a pasted key (`check_key`), the cheapest
request each provider documents that makes no picture. Each provider is one entry of `_PROVIDERS`,
its requests and answers as its docs describe them, read 2026-12-07. The key never appears in a
message or a log line (docs/adr/2026-12-07-the-user-picks-who-makes-atlass-pictures.md)."""

import asyncio
import base64
import binascii
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import httpx2

from atlas.image_models import (
    ImageModel,
    ImageProvider,
    PicturePrice,
    ProviderId,
    Ratio,
    TokenPrice,
)
from atlas.model_providers import OPENROUTER_NO_TRAINING_PROVIDER

logger = logging.getLogger(__name__)

# A picture takes a few minutes at most.
_WAIT_SECONDS = 300.0
# A key's check is one small read.
_CHECK_SECONDS = 30.0
# How often a provider that makes a picture in the background (Black Forest Labs) is asked again.
POLL_SECONDS = 1.0
wait: Callable[[float], Awaitable[None]] = asyncio.sleep  # noqa: TID251 - a default tests replace

REFERENCE_TYPES = ("image/png", "image/jpeg", "image/webp")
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


# Why the user's account pays for no picture: it never bought credit, the credit is spent, or the
# key has spent the limit the user gave it.
type Short = Literal["never_bought", "spent", "key_limit"]


class NoCredit(NotMade):
    """The provider refused before it began, for want of credit (`short`); nothing was billed."""

    def __init__(self, message: str, short: Short, *, detail: str | None = None) -> None:
        super().__init__(message, 0.0, status=402, detail=detail)
        self.short: Short = short


# What each provider last said the user's credit is short of. A picture made clears it, and it goes
# with the process: the next picture asked for hears it again, at no cost.
_short: dict[ProviderId, Short] = {}


def short_of_credit(provider: ImageProvider) -> Short | None:
    """What the user's credit at `provider` is short of, as it last said; None when nothing."""
    return _short.get(provider.id)


def heard_credit(provider: ImageProvider, short: Short | None) -> None:
    """Keep what `provider` just said of the credit behind the key in use. An account that never
    bought any is refused a picture as one that spent it all is, and stays the first."""
    if short is None:
        _short.pop(provider.id, None)
    elif not (short == "spent" and _short.get(provider.id) == "never_bought"):
        _short[provider.id] = short


@dataclass(frozen=True)
class PutRight:
    """What puts a want of credit right: the words of its key, and the page it opens."""

    key: str
    at: str


def put_right(provider: ImageProvider, short: Short) -> PutRight:
    if short == "key_limit":
        return PutRight("Raise the limit", provider.keys_at)
    return PutRight("Add credit", provider.credit_at)


@dataclass(frozen=True)
class KeyCheck:
    """Whether a key worked, and what to tell the user about it in a sentence; `short` when the
    provider says the credit behind it is."""

    works: bool
    said: str
    short: Short | None = None


def http_client(timeout: float = _WAIT_SECONDS) -> httpx2.AsyncClient:
    """The HTTP client every provider's call goes through; tests replace it with fake APIs."""
    return httpx2.AsyncClient(timeout=timeout)


type _Make = Callable[
    [httpx2.AsyncClient, ImageModel, str, str, Ratio, Sequence[Reference]], Awaitable[Made]
]


# --- OpenAI: developers.openai.com/api/reference/resources/images ----------------------------

# The size OpenAI's GPT image models make each ratio at: both sides multiples of 16, within the
# model's pixel limits.
_OPENAI_SIZES: Mapping[Ratio, str] = {
    "1:1": "1024x1024",
    "4:3": "1536x1152",
    "3:4": "1152x1536",
    "16:9": "1536x864",
    "9:16": "864x1536",
}
# What a call is reserved at before it is sent: every character of the description a text token,
# and at most this many tokens a reference picture and for the picture made. The usage OpenAI
# reports settles it.
_MOST_TOKENS_A_REFERENCE = 6_000
_MOST_TOKENS_MADE = 10_000


async def _openai(
    client: httpx2.AsyncClient,
    model: ImageModel,
    key: str,
    description: str,
    ratio: Ratio,
    references: Sequence[Reference],
) -> Made:
    headers = {"Authorization": f"Bearer {key}"}
    fields = {
        "model": model.model,
        "prompt": description,
        "size": _OPENAI_SIZES[ratio],
        "output_format": "png",
    }
    if references:
        response = await client.post(
            "https://api.openai.com/v1/images/edits",
            headers=headers,
            data=fields,
            files=[("image[]", (each.name, each.content, each.media_type)) for each in references],
        )
    else:
        response = await client.post(
            "https://api.openai.com/v1/images/generations", headers=headers, json=fields
        )
    said = _answer(response, model.provider)
    picture = _decoded(_at(said, "data", 0, "b64_json"), model.provider)
    usage = _at(said, "usage")
    if usage is None or not isinstance(model.price, TokenPrice):
        return Made(picture, "image/png", None)
    tokens_in, tokens_out = _count(usage, "input_tokens"), _count(usage, "output_tokens")
    cost = model.price.cost(
        text_in=_count(usage, "input_tokens_details", "text_tokens"),
        picture_in=_count(usage, "input_tokens_details", "image_tokens"),
        picture_out=tokens_out,
    )
    return Made(picture, "image/png", cost, tokens_in, tokens_out)


def _openai_most(model: ImageModel, description: str, references: int) -> float:
    if not isinstance(model.price, TokenPrice):
        return _list_cost(model, references)
    return model.price.cost(
        text_in=len(description),
        picture_in=references * _MOST_TOKENS_A_REFERENCE,
        picture_out=_MOST_TOKENS_MADE,
    )


def _openai_check(key: str) -> httpx2.Request:
    return httpx2.Request(
        "GET", "https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {key}"}
    )


# --- Google Gemini: aistudio.google.com/api-reference/generate-content ------------------------

_GEMINI = "https://generativelanguage.googleapis.com/v1beta"


async def _gemini(
    client: httpx2.AsyncClient,
    model: ImageModel,
    key: str,
    description: str,
    ratio: Ratio,
    references: Sequence[Reference],
) -> Made:
    parts: list[dict[str, Any]] = [{"text": description}]
    parts += [
        {
            "inlineData": {
                "mimeType": each.media_type,
                "data": base64.b64encode(each.content).decode(),
            }
        }
        for each in references
    ]
    response = await client.post(
        f"{_GEMINI}/models/{model.model}:generateContent",
        headers={"x-goog-api-key": key},
        json={
            "contents": [{"parts": parts}],
            "generationConfig": {
                "responseModalities": ["IMAGE"],
                "imageConfig": {"aspectRatio": ratio, "imageSize": "1K"},
            },
        },
    )
    said = _answer(response, model.provider)
    parts = _list(_at(said, "candidates", 0, "content", "parts"))
    picture = next(
        (_at(part, "inlineData") or _at(part, "inline_data") for part in parts if _inline(part)),
        None,
    )
    if picture is None:
        why = _at(said, "promptFeedback", "blockReason") or _at(
            said, "candidates", 0, "finishReason"
        )
        raise NotMade(
            f"{model.provider.name} didn't make the picture"
            + (f": it gave the reason {why}." if isinstance(why, str) else "."),
            0.0,
            status=response.status_code,
            detail=str(why),
        )
    media_type = _at(picture, "mimeType") or _at(picture, "mime_type") or "image/png"
    return Made(
        _decoded(_at(picture, "data"), model.provider),
        str(media_type),
        _list_cost(model, len(references)),
    )


def _inline(part: Any) -> bool:
    return bool(_at(part, "inlineData") or _at(part, "inline_data"))


def _gemini_check(key: str) -> httpx2.Request:
    return httpx2.Request("GET", f"{_GEMINI}/models", headers={"x-goog-api-key": key})


def _gemini_refuses(response: httpx2.Response) -> bool:
    # Gemini answers a wrong key with 400 INVALID_ARGUMENT, told apart by its reason, and a
    # blocked or leaked one with 403 (atlas/model_providers.py, probed 2026-12-03).
    if response.status_code in (401, 403):
        return True
    if response.status_code != 400:
        return False
    details = _list(_at(_json(response), "error", "details"))
    return any(_at(detail, "reason") == "API_KEY_INVALID" for detail in details)


# --- xAI: docs.grok.com/developers/rest-api-reference/inference/images ------------------------

# xAI counts what a call cost in ticks: 10 billion to the dollar.
_TICKS_A_DOLLAR = 10_000_000_000


async def _xai(
    client: httpx2.AsyncClient,
    model: ImageModel,
    key: str,
    description: str,
    ratio: Ratio,
    references: Sequence[Reference],
) -> Made:
    body: dict[str, Any] = {
        "model": model.model,
        "prompt": description,
        "aspect_ratio": ratio,
        "resolution": "1k",
        "quality": "low",
        "response_format": "b64_json",
    }
    pictures = [{"url": each.data_url(), "type": "image_url"} for each in references]
    if len(pictures) == 1:
        body["image"] = pictures[0]
    elif pictures:
        body["images"] = pictures
    kind = "edits" if references else "generations"
    response = await client.post(
        f"https://api.x.ai/v1/images/{kind}",
        headers={"Authorization": f"Bearer {key}"},
        json=body,
    )
    said = _answer(response, model.provider)
    ticks = _at(said, "usage", "cost_in_usd_ticks")
    cost = (
        ticks / _TICKS_A_DOLLAR
        if isinstance(ticks, int | float)
        else _list_cost(model, len(references))
    )
    media_type = _at(said, "data", 0, "mime_type")
    return Made(
        _decoded(_at(said, "data", 0, "b64_json"), model.provider),
        media_type if isinstance(media_type, str) else "image/jpeg",
        cost,
    )


def _xai_check(key: str) -> httpx2.Request:
    return httpx2.Request(
        "GET", "https://api.x.ai/v1/api-key", headers={"Authorization": f"Bearer {key}"}
    )


def _xai_refuses(response: httpx2.Response) -> bool:
    # xAI answers a wrong key with 400 "Incorrect API key provided" (probed 2026-12-07); its
    # debugging page also lists 401, and 403 for a blocked one. Its key read answers 200 for a key
    # it has turned off or blocked, and says so.
    if response.status_code in (401, 403):
        return True
    said = _json(response)
    if response.status_code == 400:
        words = _at(said, "error")
        words = _at(words, "message") if isinstance(words, dict) else words
        return isinstance(words, str) and "api key" in words.lower()
    return response.is_success and any(
        _at(said, flag) is True for flag in ("api_key_blocked", "api_key_disabled", "team_blocked")
    )


# --- Black Forest Labs: docs.bfl.ml/api-reference, flux-3.1-image -----------------------------

# BFL counts in credits: 100 to the dollar.
_CREDITS_A_DOLLAR = 100
# A request still being worked on, as its poll says.
_BFL_WORKING = frozenset({"Pending", "Reasoning", "Generating"})


async def _bfl(
    client: httpx2.AsyncClient,
    model: ImageModel,
    key: str,
    description: str,
    ratio: Ratio,
    references: Sequence[Reference],
) -> Made:
    body: dict[str, Any] = {
        "prompt": description,
        "aspect_ratio": ratio,
        "resolution": "1MP",
        "mode": "quality",
        "output_format": "png",
    }
    if references:
        body["images"] = [base64.b64encode(each.content).decode() for each in references]
    response = await client.post(
        f"https://api.bfl.ai/v1/{model.model}", headers={"x-key": key}, json=body
    )
    said = _answer(response, model.provider)
    credits = _at(said, "cost")
    cost = (
        credits / _CREDITS_A_DOLLAR
        if isinstance(credits, int | float)
        else _list_cost(model, len(references))
    )
    polling = _at(said, "polling_url")
    if not isinstance(polling, str):
        raise NotMade(f"{model.provider.name}'s answer held no picture.", None, status=200)
    # Asked for, the picture is made and billed in the background: from here on a failure
    # leaves whether it was billed unknown.
    while True:
        await wait(POLL_SECONDS)
        polled = await client.get(polling, headers={"x-key": key})
        if polled.is_error:
            raise NotMade(
                f"{model.provider.name} stopped answering about the picture.",
                None,
                status=polled.status_code,
            )
        state = _json(polled)
        status = _at(state, "status")
        if status in _BFL_WORKING:
            continue
        if status == "Ready":
            break
        reasons = _at(state, "details", "Moderation Reasons")
        why = ", ".join(str(each) for each in _list(reasons)) or str(status)
        raise NotMade(
            f"{model.provider.name} didn't make the picture: {why}.",
            None,
            status=polled.status_code,
            detail=str(status),
        )
    sample = _at(state, "result", "sample")
    if not isinstance(sample, str):
        raise NotMade(f"{model.provider.name}'s answer held no picture.", None, status=200)
    # The picture's address lasts minutes: fetched now, with no key (it is signed).
    picture = await client.get(sample)
    if picture.is_error or not picture.content:
        raise NotMade(
            f"{model.provider.name} made the picture but it couldn't be fetched.",
            cost,
            status=picture.status_code,
        )
    media_type = picture.headers.get("content-type", "image/png").split(";")[0].strip()
    return Made(picture.content, media_type, cost)


def _bfl_check(key: str) -> httpx2.Request:
    return httpx2.Request("GET", "https://api.bfl.ai/v1/credits", headers={"x-key": key})


def _bfl_refuses(response: httpx2.Response) -> bool:
    # A key BFL doesn't know is 403 "Not authenticated"; one not shaped as its keys are is 422
    # "Invalid API key format" (probed 2026-12-07).
    if response.status_code in (401, 403):
        return True
    words = _at(_json(response), "detail")
    return response.status_code == 422 and isinstance(words, str) and "api key" in words.lower()


# --- OpenRouter: openrouter.ai/docs/api/api-reference/images/generate-an-image ---------------


async def _openrouter(
    client: httpx2.AsyncClient,
    model: ImageModel,
    key: str,
    description: str,
    ratio: Ratio,
    references: Sequence[Reference],
) -> Made:
    body: dict[str, Any] = {
        "model": model.model,
        "prompt": description,
        "aspect_ratio": ratio,
        "resolution": "1K",
        "provider": dict(OPENROUTER_NO_TRAINING_PROVIDER),
    }
    if references:
        body["input_references"] = [
            {"type": "image_url", "image_url": {"url": each.data_url()}} for each in references
        ]
    response = await client.post(
        "https://openrouter.ai/api/v1/images",
        headers={"Authorization": f"Bearer {key}"},
        json=body,
    )
    if response.status_code == 402:
        raise _openrouter_refusal(response, model.provider)
    said = _answer(response, model.provider)
    # An error after the picture was begun comes inside a 200.
    if (words := _at(said, "error", "message")) is not None:
        raise NotMade(f"{model.provider.name} didn't make the picture: {words}", None, status=200)
    charged = _at(said, "usage", "cost")
    media_type = _at(said, "data", 0, "media_type")
    return Made(
        _decoded(_at(said, "data", 0, "b64_json"), model.provider),
        media_type if isinstance(media_type, str) else "image/png",
        float(charged) if isinstance(charged, int | float) else _list_cost(model, len(references)),
    )


def _openrouter_refusal(response: httpx2.Response, provider: ImageProvider) -> NotMade:
    """A 402, by the limit it names (openrouter.ai/docs/api_reference/limits, Handling 402 errors,
    read 2026-12-23). A small balance also caps what may be in the making at once, which passes by
    itself."""
    detail = _reason(response)
    match _at(_json(response), "error", "metadata", "limit_source"):
        case "openrouter_in_flight_budget":
            return NotMade(
                f"{provider.name} is still settling the last pictures, so it made none. Ask again "
                "in a minute.",
                0.0,
                status=402,
                detail=detail,
            )
        case "openrouter_key_limit":
            return NoCredit(
                f"Atlas's {provider.name} key has spent the limit you gave it.",
                "key_limit",
                detail=detail,
            )
        case _:
            return NoCredit(f"{provider.name} is out of credit.", "spent", detail=detail)


def _openrouter_short(response: httpx2.Response) -> Short | None:
    """What a key's own read says of its credit: `is_free_tier` is an account that never paid."""
    said = _at(_json(response), "data")
    left = _at(said, "limit_remaining")
    if isinstance(left, int | float) and left <= 0:
        return "key_limit"
    return "never_bought" if _at(said, "is_free_tier") is True else None


def _openrouter_check(key: str) -> httpx2.Request:
    return httpx2.Request(
        "GET", "https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"}
    )


# --- The table -------------------------------------------------------------------------------


def _refuses_401_403(response: httpx2.Response) -> bool:
    return response.status_code in (401, 403)


def _list_cost(model: ImageModel, references: int) -> float:
    price = model.price
    if isinstance(price, PicturePrice):
        return price.cost(references)
    return _openai_most(model, "", references)


def _list_most(model: ImageModel, _description: str, references: int) -> float:
    return _list_cost(model, references)


@dataclass(frozen=True)
class _Provider:
    """How one provider is asked for a picture, the most one call can cost, the free request that
    checks a key, how it says it refused the key, and what the check says of the key's credit."""

    make: _Make
    check: Callable[[str], httpx2.Request]
    most: Callable[[ImageModel, str, int], float] = _list_most
    refuses: Callable[[httpx2.Response], bool] = _refuses_401_403
    short: Callable[[httpx2.Response], Short | None] = lambda _: None


_PROVIDERS: dict[ProviderId, _Provider] = {
    "openai": _Provider(_openai, _openai_check, _openai_most),
    "gemini": _Provider(_gemini, _gemini_check, refuses=_gemini_refuses),
    "xai": _Provider(_xai, _xai_check, refuses=_xai_refuses),
    "bfl": _Provider(_bfl, _bfl_check, refuses=_bfl_refuses),
    "openrouter": _Provider(_openrouter, _openrouter_check, short=_openrouter_short),
}


def most_cost(model: ImageModel, description: str, references: int) -> float:
    """The most one call can cost, reserved before it is sent."""
    return _PROVIDERS[model.provider.id].most(model, description, references)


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
    provider = model.provider
    try:
        async with http_client() as client, asyncio.timeout(_WAIT_SECONDS):
            made = await _PROVIDERS[provider.id].make(
                client, model, key, description, ratio, references
            )
    except NoCredit as refused:
        heard_credit(provider, refused.short)
        raise
    except (httpx2.HTTPError, TimeoutError) as error:
        raise NotMade(
            f"{provider.name} didn't answer, so no picture was made.",
            None,
            detail=f"{type(error).__name__}: {error}",
        ) from error
    heard_credit(provider, None)
    return made


async def check_key(provider: ImageProvider, key: str) -> KeyCheck:
    """Whether `provider` takes `key`, by the cheapest request it documents that makes no picture,
    said plainly for Settings."""
    entry = _PROVIDERS[provider.id]
    try:
        async with http_client(_CHECK_SECONDS) as client:
            response = await client.send(entry.check(key))
    except httpx2.HTTPError:
        return KeyCheck(False, f"Atlas couldn't reach {provider.name}. Try again.")
    if entry.refuses(response):
        logger.info("%s refused the image key: HTTP %d", provider.name, response.status_code)
        return KeyCheck(False, f"{provider.name} refused this key. Check you copied all of it.")
    if response.is_error:
        logger.warning(
            "%s couldn't check the image key: HTTP %d", provider.name, response.status_code
        )
        return KeyCheck(False, f"Atlas couldn't check the key: {_failure(response, provider)}.")
    return KeyCheck(True, f"Your {provider.name} key works.", entry.short(response))


def _answer(response: httpx2.Response, provider: ImageProvider) -> Any:
    """The provider's JSON answer; NotMade, costing nothing, when it answered with an error."""
    if _PROVIDERS[provider.id].refuses(response):
        logger.info("%s refused the image key: HTTP %d", provider.name, response.status_code)
        raise NotMade(
            f"{provider.name} refused the key, so no picture was made. "
            "Check it in Settings › Image.",
            0.0,
            status=response.status_code,
        )
    if response.is_error:
        reason = _reason(response) or _failure(response, provider)
        logger.warning("%s made no picture: HTTP %d", provider.name, response.status_code)
        raise NotMade(
            f"{provider.name} didn't make the picture: {reason}",
            0.0,
            status=response.status_code,
            detail=reason,
        )
    if not isinstance(_json(response), dict):
        raise NotMade(f"{provider.name}'s answer held no picture.", None, status=200)
    return _json(response)


def _json(response: httpx2.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def _at(said: Any, *path: str | int) -> Any:
    for step in path:
        try:
            said = said[step]
        except (LookupError, TypeError):
            return None
    return said


def _list(said: Any) -> list[Any]:
    return list(said) if isinstance(said, list) else []  # pyright: ignore[reportUnknownArgumentType] - a JSON answer's list


def _count(said: Any, *path: str) -> int:
    found = _at(said, *path)
    return int(found) if isinstance(found, int | float) else 0


def _decoded(encoded: Any, provider: ImageProvider) -> bytes:
    try:
        content = base64.b64decode(encoded if isinstance(encoded, str) else "", validate=True)
    except binascii.Error as error:
        raise NotMade(f"{provider.name}'s answer held no picture.", None, status=200) from error
    if not content:
        raise NotMade(f"{provider.name}'s answer held no picture.", None, status=200)
    return content


def _reason(response: httpx2.Response) -> str | None:
    """The provider's own words for an error, when its body has them. Never the whole body: a
    refusal can quote part of the key."""
    said = _json(response)
    for path in (("error", "message"), ("message",), ("detail",), ("error",)):
        words = _at(said, *path)
        if isinstance(words, str) and words:
            return words
    return None


def _failure(response: httpx2.Response, provider: ImageProvider) -> str:
    status = response.status_code
    match status:
        case 402:
            return "the account is out of credit (HTTP 402)"
        case 429:
            return "too many requests for now (HTTP 429)"
        case _ if status >= 500:
            return f"a problem on {provider.name}'s side (HTTP {status})"
        case _:
            return f"the request was turned down (HTTP {status})"
