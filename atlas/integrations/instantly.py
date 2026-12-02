"""Instantly, through its REST API v2 with a key the rep pasted
(docs/adr/2026-10-10-campaign-tools-through-their-apis-apollo-through-its-mcp.md): its app as the
providers list holds it; testing a key at connect (one read of the campaigns), whose workspace it
is, and whether the workspace's webhooks show something already recording its emails in a CRM;
and one request as the rep, kept within Instantly's limits and its refusals read into
ProviderError.

Instantly counts 100 requests a second and 6,000 a minute per workspace, across every key, and
listing emails 20 a minute on top; Atlas holds one key per workspace, so each key's `Pace` keeps
them for the whole process. A 401 or 403
means the key no longer works (`needs_reconnect`): a key never refreshes.
"""

import asyncio
import hashlib
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.integrations.errors import ProviderError, retry_after, still_allowed
from atlas.integrations.json_shapes import items_answer
from atlas.integrations.keys import Guess, KeyAccount, KeyRefused
from atlas.integrations.oauth import OAuthApp

type Json = dict[str, Any]

BASE = "https://api.instantly.ai/api/v2"
NAME = "Instantly"

# Instantly's limits per workspace: (requests, in seconds).
LIMITS = ((100, 1.0), (6_000, 60.0))
# Requests with a lower limit of their own, kept on top of the workspace's: listing emails "has a
# rate limit of 20 requests per minute, unlike other API endpoints".
OWN_LIMITS: dict[tuple[str, str], tuple[tuple[int, float], ...]] = {
    ("GET", "/emails"): ((20, 60.0),),
}

# The connection's setting for whether something already records Instantly's emails in the
# rep's CRM.
CRM_RECORDING = "crm_recording"


def instantly_app() -> OAuthApp:
    """Instantly as the providers list holds it. It takes a key, not a sign-in, so the app only
    names it."""
    return OAuthApp(
        provider="instantly",
        name=NAME,
        client_id="",
        client_secret="",
        authorize_url="",
        token_url="",
        scopes=(),
    )


class Pace:
    """Instantly's limits for one workspace: a request waits its turn until it would be within
    every limit (`LIMITS`, and its own in `OWN_LIMITS`), counted over the requests already sent."""

    def __init__(
        self,
        *,
        # real clock: Instantly's limits, which move to the engine's clock in ESO-360
        now: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._now = now
        self._sleep = sleep
        # When each request was sent: every request's, and each request with its own limit's.
        self._sent: dict[tuple[str, str] | None, deque[float]] = {None: deque()}

    async def turn(self, method: str = "GET", path: str = "") -> None:
        """Wait until `method` `path` may go, and count it as sent."""
        counted: list[tuple[deque[float], tuple[tuple[int, float], ...]]] = [
            (self._sent[None], LIMITS)
        ]
        if (method, path) in OWN_LIMITS:
            sent = self._sent.setdefault((method, path), deque())
            counted.append((sent, OWN_LIMITS[(method, path)]))
        while True:
            now = self._now()
            for sent, limits in counted:
                longest = max(seconds for _, seconds in limits)
                while sent and sent[0] <= now - longest:
                    sent.popleft()
            waits = [
                _wait(sent, now, most, seconds)
                for sent, limits in counted
                for most, seconds in limits
            ]
            wait = max(waits, default=0)
            if wait <= 0:
                for sent, _ in counted:
                    sent.append(now)
                return
            await self._sleep(wait)


def _wait(sent: deque[float], now: float, most: int, seconds: float) -> float:
    """How long until fewer than `most` of `sent` were sent in the last `seconds`."""
    recent = [at for at in sent if at > now - seconds]
    if len(recent) < most:
        return 0.0
    return recent[-most] + seconds - now


# One per key, for the whole process: every run's requests to a workspace share its limits.
_PACES: dict[str, Pace] = {}


def _pace(key: str) -> Pace:
    return _PACES.setdefault(hashlib.sha256(key.encode()).hexdigest(), Pace())


async def request(
    http: httpx.AsyncClient,
    key: str,
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    body: Json | None = None,
) -> Json:
    """Instantly's answer to `method` `path` (under `BASE`, such as "/campaigns") as the rep,
    once Instantly's limits let it go. Raises ProviderError (`needs_reconnect` for a 401 or 403,
    `rate_limited` with Instantly's Retry-After, `not_allowed` for a plan without it,
    `not_found`, `failed`), httpx errors when Instantly doesn't answer."""
    response = await _send(http, key, method, path, params=params, body=body)
    if response.is_success:
        return items_answer(response)
    raise _problem(response)


async def check_key(http: httpx.AsyncClient, key: str) -> KeyAccount:
    """Whose workspace `key` is, once one read of its campaigns works, with Atlas's guess at
    whether something already records its emails in a CRM (from its webhooks; no guess when it
    can't read them). Raises KeyRefused in the rep's words: a wrong key, a plan without API
    access, a key without the scopes, Instantly busy or not answering."""
    await _checked(http, key, "/campaigns", {"limit": 1}, "your campaigns")
    workspace = await _checked(http, key, "/workspaces/current", None, "your workspace")
    workspace_id, name = str(workspace.get("id") or ""), str(workspace.get("name") or "")
    if not workspace_id:
        raise KeyRefused("Instantly didn't say which workspace that key is for. Try again.")
    guesses: dict[str, Guess] = {}
    recorder = await _recorder(http, key)
    if recorder:
        guesses[CRM_RECORDING] = Guess(
            "yes",
            f"Your Instantly sends its emails to {recorder}, which records them in a CRM.",
        )
    return KeyAccount(key=workspace_id, name=name or workspace_id, guesses=guesses)


async def _checked(
    http: httpx.AsyncClient, key: str, path: str, params: dict[str, Any] | None, what: str
) -> Json:
    try:
        response = await _send(http, key, "GET", path, params=params)
    except httpx.HTTPError as error:
        raise KeyRefused("Instantly didn't answer. Nothing was stored; try again.") from error
    if response.is_success:
        return items_answer(response)
    status, message = response.status_code, _message(response).lower()
    if status == 401:
        raise KeyRefused(
            "Instantly didn't accept that key. Check you copied all of it, then try again."
        )
    if status == 402 or (status == 403 and any(w in message for w in ("plan", "upgrade"))):
        raise KeyRefused(
            "Instantly says your plan doesn't let apps connect. Move to a plan with API access,"
            " then try again."
        )
    if status == 403:
        raise KeyRefused(
            f"That key isn't allowed to read {what}. In Instantly, make a key with all scopes,"
            " then paste it here."
        )
    if status == 429:
        raise KeyRefused("Instantly is busy just now. Nothing was stored; try again in a minute.")
    raise KeyRefused(f"Instantly answered with an error ({status}). Nothing was stored; try again.")


async def _recorder(http: httpx.AsyncClient, key: str) -> str | None:
    """The CRM recorder the workspace's webhooks point at (OutboundSync, Zapier, Make), if any;
    None also when Instantly won't list them (they need its Hypergrowth plan)."""
    try:
        hooks = await request(http, key, "GET", "/webhooks", params={"limit": 100})
    except (ProviderError, httpx.HTTPError):
        return None
    for hook in cast(list[object], hooks.get("items") or []):
        target = cast(Json, hook).get("target_hook_url") if isinstance(hook, dict) else None
        host = (urlsplit(target).hostname or "") if isinstance(target, str) else ""
        recorder = _recorder_at(host.lower())
        if recorder:
            return recorder
    return None


def _recorder_at(host: str) -> str | None:
    """The CRM recorder a webhook host belongs to: OutboundSync, Zapier, or Make (once
    Integromat, and its hooks are hook.<region>.make.com)."""
    if _within(host, "outboundsync.com"):
        return "OutboundSync"
    if _within(host, "hooks.zapier.com"):
        return "Zapier"
    if (host.startswith("hook.") and _within(host, "make.com")) or _within(host, "integromat.com"):
        return "Make"
    return None


async def keep_within(key: str, method: str, path: str) -> None:
    """Wait under the same workspace and endpoint limits as the native campaign client, then
    check the call again (`still_allowed`): raises ProviderError `not_allowed` when what began
    to wait was taken back meanwhile, a launch of a campaign the user paused among it."""
    await _pace(key).turn(method, path)
    still_allowed()


async def _send(
    http: httpx.AsyncClient,
    key: str,
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    body: Json | None = None,
) -> httpx.Response:
    await keep_within(key, method, path)
    return await http.request(
        method,
        BASE + path,
        params=params,
        json=body,
        headers={"Authorization": f"Bearer {key}"},
    )


def _problem(response: httpx.Response) -> ProviderError:
    status, message = response.status_code, _message(response)
    said = f": {message}" if message else ""
    if status in (401, 403):
        return ProviderError("needs_reconnect", f"Instantly no longer accepts Atlas's key{said}.")
    if status == 429:
        return ProviderError(
            "rate_limited",
            "Instantly says Atlas is asking too often.",
            retry_after=retry_after(response),
        )
    if status == 402:
        return ProviderError("not_allowed", f"Instantly says your plan doesn't include this{said}.")
    if status == 404:
        return ProviderError("not_found", f"Instantly has no such item{said}.")
    return ProviderError(
        "failed", f"Instantly answered with an error ({status}){said}.", status=status
    )


def _message(response: httpx.Response) -> str:
    """Instantly's own words in an error body (`message`); empty when it gave none."""
    try:
        body: object = response.json()
    except ValueError:
        return ""
    message = cast(Json, body).get("message") if isinstance(body, dict) else None
    return message.strip().rstrip(".") if isinstance(message, str) else ""


def _within(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)
