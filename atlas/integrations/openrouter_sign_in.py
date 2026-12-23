"""OpenRouter's sign-in for an app that wants a key of the user's own: its approval page, then the
code the browser brings back traded for the key (openrouter.ai/docs/guides/overview/auth/oauth,
read 2026-12-23). Atlas registers nothing and holds no secret: PKCE ties the code to the page it
came from. The key and the code never appear in a message or a log line
(docs/adr/2026-12-23-openrouter-connects-by-signing-in.md)."""

import logging
from typing import Any
from urllib.parse import urlencode

import httpx2

from atlas import provider_keys
from atlas.credential_values import remember
from atlas.integrations import image_providers

logger = logging.getLogger(__name__)

APPROVAL_PAGE = "https://openrouter.ai/auth"
_KEYS = "https://openrouter.ai/api/v1/auth/keys"
_WAIT_SECONDS = 30.0

# The most the new key may spend, filled in on the page for the user to change.
KEY_LIMIT_USD = 5
# What that much credit costs by card before tax: 5.5%, and at least $0.80
# (openrouter.ai/docs/faq, Pricing and Fees, read 2026-12-23).
CREDIT_BY_CARD = "$5.80"


class CodeRefused(Exception):
    """OpenRouter wouldn't trade the code: over 10 minutes old, used, or not this page's."""


class NoAnswer(Exception):
    """OpenRouter didn't answer, or answered with no key."""


def approval_page(*, back: str, state: str, challenge: str) -> str:
    """The page the user approves Atlas on, which sends their browser `back` with `state`."""
    query = {
        "callback_url": back,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
        "key_label": "Atlas",
        "limit": str(KEY_LIMIT_USD),
    }
    return f"{APPROVAL_PAGE}?{urlencode(query)}"


async def exchange(code: str, verifier: str) -> str:
    """The user's new key, for the `code` their browser came back with and the `verifier` of the
    page it came from."""
    body = {"code": code, "code_verifier": verifier, "code_challenge_method": "S256"}
    try:
        async with image_providers.http_client(_WAIT_SECONDS) as client:
            response = await client.post(_KEYS, json=body)
    except httpx2.HTTPError as error:
        logger.warning("OpenRouter didn't answer a sign-in's return: %s", type(error).__name__)
        raise NoAnswer from None
    if response.status_code in (400, 403):
        logger.info("OpenRouter refused a sign-in's code: HTTP %d", response.status_code)
        raise CodeRefused
    key = _key(response)
    remember(key)
    if response.is_error or key is None:
        logger.warning("OpenRouter gave a sign-in no key: HTTP %d", response.status_code)
        raise NoAnswer
    try:
        return provider_keys.checked(key)
    except provider_keys.KeyRefused:
        logger.warning("OpenRouter gave a sign-in something that is no key")
        raise NoAnswer from None


def _key(response: httpx2.Response) -> str | None:
    try:
        said: Any = response.json()
    except ValueError:
        return None
    key = said.get("key") if isinstance(said, dict) else None  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType] - OpenRouter's JSON
    return key if isinstance(key, str) else None
