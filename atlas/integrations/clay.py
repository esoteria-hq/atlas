"""Clay, through its public API (v0) with a key the user pasted
(docs/adr/2026-10-10-campaign-tools-through-their-apis-apollo-through-its-mcp.md). Only a 401, or a
403 on `/me`, means the key no longer works (`needs_reconnect`): Clay refuses other things to a
good key with a 403.
"""

from collections.abc import Mapping
from typing import Any, cast
from urllib.parse import quote

import httpx

from atlas.integrations.errors import ProviderError, retry_after
from atlas.integrations.json_shapes import items_answer, json_object
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.integrations.oauth import OAuthApp

type Json = dict[str, Any]

BASE = "https://api.clay.com/public/v0"
NAME = "Clay"

# Who the key is: the one read whose 403 means the key itself lost its way in.
WHO_AM_I = "/me"

# The connection's settings: the id of the user's Atlas research function, and its credits per
# company.
FUNCTION_ID = "function_id"
CREDITS_PER_COMPANY = "credits_per_company"

FUNCTION_NOT_FOUND = (
    "Clay can't find that research function, or its API access is off. Check its id and that API"
    " access is on in its Details, then connect again with it."
)


def clay_app() -> OAuthApp:
    """Clay as the providers list holds it. It takes a key, not a sign-in, so the app only names
    it."""
    return OAuthApp(
        provider="clay",
        name=NAME,
        client_id="",
        client_secret="",
        authorize_url="",
        token_url="",
        scopes=(),
    )


async def request(
    http: httpx.AsyncClient,
    key: str,
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    body: Json | None = None,
) -> Json:
    """Clay's answer to `method` `path` (under `BASE`, such as "/credits/balance") as the user.
    Raises ProviderError (`needs_reconnect` for a 401, or a 403 on `/me`; `not_allowed` for any
    other 403 or a 402, in Clay's words; `rate_limited` with Clay's Retry-After; `not_found`;
    `failed`), httpx errors when Clay doesn't answer."""
    response = await _send(http, key, method, path, params=params, body=body)
    if response.is_success:
        return items_answer(response)
    raise _problem(response, path)


def routine_path(function_id: str) -> str:
    """Where Clay runs the user's function (`/routines/function:t_...`), from its id as the user
    pasted it, with `function:` in front or not."""
    routine = function_id if function_id.startswith("function:") else f"function:{function_id}"
    return "/routines/" + quote(routine, safe=":")


async def check_key(http: httpx.AsyncClient, key: str, settings: Mapping[str, str]) -> KeyAccount:
    """Whose Clay workspace and user `key` is, once `GET /me` works, named by the workspace. The
    research function in `settings` is then checked without spending; one Clay can't find is the
    account's `notice`, never a refusal. Raises KeyRefused in the user's words: a wrong key, a key
    shut out, Clay busy or not answering."""
    try:
        response = await _send(http, key, "GET", WHO_AM_I)
    except httpx.HTTPError as error:
        raise KeyRefused("Clay didn't answer. Nothing was stored; try again.") from error
    if not response.is_success:
        raise _refused(response)
    me = items_answer(response)
    user, workspace = json_object(me.get("user")), json_object(me.get("workspace"))
    user_id, workspace_id = str(user.get("id") or ""), str(workspace.get("id") or "")
    if not (user_id and workspace_id):
        raise KeyRefused("Clay didn't say which workspace that key is for. Try again.")
    name = str(workspace.get("name") or user.get("email") or workspace_id)
    function_id = settings.get(FUNCTION_ID)
    notice = await _function_notice(http, key, function_id) if function_id else None
    return KeyAccount(key=f"{workspace_id}:{user_id}", name=name, notice=notice)


async def _function_notice(http: httpx.AsyncClient, key: str, function_id: str) -> str | None:
    try:
        await request(http, key, "POST", routine_path(function_id) + "/run-batch/upload-url")
    except ProviderError as problem:
        if problem.kind == "not_found":
            return FUNCTION_NOT_FOUND
        return f"Atlas couldn't check your research function: {problem}"
    except httpx.HTTPError:
        return "Clay didn't answer when Atlas checked your research function. Connect again to try."
    return None


def _refused(response: httpx.Response) -> KeyRefused:
    status, message = response.status_code, _message(response)
    if status == 401:
        return KeyRefused(
            "Clay didn't accept that key. Check you copied all of it, then try again."
        )
    if status == 403:
        said = f" ({message})" if message else ""
        return KeyRefused(
            f"Clay didn't let that key in{said}. Make a new key in Clay's settings, then paste"
            " it here."
        )
    if status == 429:
        return KeyRefused("Clay is busy just now. Nothing was stored; try again in a minute.")
    return KeyRefused(f"Clay answered with an error ({status}). Nothing was stored; try again.")


async def _send(
    http: httpx.AsyncClient,
    key: str,
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    body: Json | None = None,
) -> httpx.Response:
    return await http.request(
        method, BASE + path, params=params, json=body, headers={"clay-api-key": key}
    )


def _problem(response: httpx.Response, path: str) -> ProviderError:
    status, message = response.status_code, _message(response)
    said = f": {message}" if message else ""
    if status == 401 or (status == 403 and path == WHO_AM_I):
        return ProviderError("needs_reconnect", f"Clay no longer accepts Atlas's key{said}.")
    if status == 403:
        return ProviderError("not_allowed", f"Clay didn't allow this{said}.")
    if status == 402:
        return ProviderError("not_allowed", f"Clay says your plan doesn't include this{said}.")
    if status == 429:
        return ProviderError(
            "rate_limited",
            "Clay says Atlas is asking too often.",
            retry_after=retry_after(response),
        )
    if status == 404:
        return ProviderError("not_found", f"Clay can't find that{said}.")
    return ProviderError("failed", f"Clay answered with an error ({status}){said}.", status=status)


def _message(response: httpx.Response) -> str:
    try:
        body: object = response.json()
    except ValueError:
        return ""
    message = cast(Json, body).get("message") if isinstance(body, dict) else None
    return message.strip().rstrip(".") if isinstance(message, str) else ""
