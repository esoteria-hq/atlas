"""Deepgram's Speak API: one stretch of a voice memo's words spoken by an Aura-2 voice, as MP3
(docs/adr/2026-11-04-atlas-speaks-voice-memos-with-deepgram-aura-2.md). Each request sends
`mip_opt_out`, so Deepgram never trains on what Atlas says, and costs its list price per
character."""

from collections.abc import AsyncIterator
from decimal import Decimal

import httpx

from atlas import provider_keys
from atlas.integrations.deepgram import KEY_NAME, refusal_words

SPEAK_URL = "https://api.deepgram.com/v1/speak"
# Deepgram refuses more than this many characters a request (413).
MOST_CHARACTERS = 2_000
MEDIA_TYPE = "audio/mpeg"
PCM_SAMPLE_RATE = 24_000
_PCM_CHUNK_BYTES = 4_800  # 100 ms of 24 kHz mono Int16 PCM
# Aura-2's pay-as-you-go list price on deepgram.com/pricing: $0.030 per 1,000 characters.
_PRICE_PER_CHARACTER = Decimal("0.030") / 1_000
_TIMEOUT = httpx.Timeout(60.0, connect=10.0)


class SpeakFailed(Exception):
    """Deepgram spoke nothing; the message says why in the user's words. `billed` is whether it
    may have charged for it (no answer came). `status` is Deepgram's HTTP status (None when no
    answer came) and `detail` its own words, or the error, for the developer's log."""

    def __init__(
        self,
        message: str,
        *,
        billed: bool = False,
        status: int | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.billed = billed
        self.status = status
        self.detail = detail or message


def speech_configured() -> bool:
    """Whether memos can be spoken: the server holds Deepgram's key."""
    return provider_keys.value(KEY_NAME) is not None


def cost(text: str) -> float:
    """What speaking `text` costs at Aura-2's list price."""
    return float(len(text) * _PRICE_PER_CHARACTER)


def http_client() -> httpx.AsyncClient:
    """The client requests go through; tests replace it with a fake Speak API."""
    return httpx.AsyncClient(timeout=_TIMEOUT)


async def speak(text: str, voice: str) -> bytes:
    """`text` (at most MOST_CHARACTERS) spoken by the Aura-2 `voice`, as MP3 bytes. Raises
    SpeakFailed."""
    key = provider_keys.value(KEY_NAME)
    if key is None:
        raise SpeakFailed("Atlas can't speak memos here: its voice isn't set up on the server.")
    if not text.strip() or len(text) > MOST_CHARACTERS:
        raise SpeakFailed(f"A stretch of speech is 1 to {MOST_CHARACTERS} characters.")
    async with http_client() as http:
        try:
            response = await http.post(
                SPEAK_URL,
                params={"model": voice, "encoding": "mp3", "mip_opt_out": "true"},
                headers={"Authorization": f"Token {key}"},
                json={"text": text},
            )
        except httpx.HTTPError as error:
            raise SpeakFailed(
                _NO_ANSWER, billed=True, detail=f"{type(error).__name__}: {error}"
            ) from error
    if response.is_error:
        raise SpeakFailed(
            _refusal(response.status_code),
            status=response.status_code,
            detail=refusal_words(response),
        )
    if not response.content:
        raise SpeakFailed(
            _NO_ANSWER, billed=True, status=response.status_code, detail="an empty answer"
        )
    return response.content


async def speak_pcm_stream(
    text: str,
    voice: str,
    *,
    sample_rate: int = PCM_SAMPLE_RATE,
) -> AsyncIterator[bytes]:
    """Stream raw linear16 mono PCM bytes from Deepgram Aura-2 Speak API."""
    key = provider_keys.value(KEY_NAME)
    if key is None:
        raise SpeakFailed("Atlas can't speak here: its Deepgram voice isn't set up on the server.")
    if not text.strip() or len(text) > MOST_CHARACTERS:
        raise SpeakFailed(f"A stretch of speech is 1 to {MOST_CHARACTERS} characters.")
    params = {
        "model": voice,
        "encoding": "linear16",
        "sample_rate": str(sample_rate),
        "container": "none",
        "mip_opt_out": "true",
    }
    try:
        async with (
            http_client() as http,
            http.stream(
                "POST",
                SPEAK_URL,
                params=params,
                headers={"Authorization": f"Token {key}"},
                json={"text": text},
            ) as response,
        ):
            if response.is_error:
                await response.aread()
                raise SpeakFailed(
                    _refusal(response.status_code),
                    status=response.status_code,
                    detail=refusal_words(response),
                )
            carry = b""
            got_any = False
            async for chunk in response.aiter_bytes(_PCM_CHUNK_BYTES):
                if not chunk:
                    continue
                data = carry + chunk
                usable = len(data) - (len(data) % 2)
                carry = data[usable:]
                if usable > 0:
                    got_any = True
                    yield data[:usable]
            if not got_any:
                raise SpeakFailed(
                    _NO_ANSWER,
                    billed=True,
                    status=response.status_code,
                    detail="an empty answer",
                )
    except SpeakFailed:
        raise
    except httpx.HTTPError as error:
        raise SpeakFailed(
            _NO_ANSWER, billed=True, detail=f"{type(error).__name__}: {error}"
        ) from error


_NO_ANSWER = "Atlas's voice didn't answer, so the memo couldn't be played. Try again soon."


def _refusal(status: int) -> str:
    match status:
        case 401 | 402 | 403:
            return (
                "Atlas's voice refused its key, so memos can't be played until it's fixed on "
                "Atlas's server."
            )
        case 429:
            return "Atlas's voice is busy. Try playing the memo again in a minute."
        case _:
            return _NO_ANSWER
