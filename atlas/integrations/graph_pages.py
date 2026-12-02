"""Microsoft Graph's pages as the Outlook readers (mail and calendar) ask them: a GET of a Graph
path, or of a next or delta link Graph gave (only ever one on Graph itself), with every id
immutable and at most `PAGE` items a page; and whether Graph no longer honours a delta link."""

from typing import Any, cast

import httpx

from atlas.integrations.errors import ProviderError, provider_error
from atlas.integrations.microsoft import GRAPH

type Json = dict[str, Any]

PAGE = 100
# What Graph answers for a delta link it no longer honours.
_SYNC_LOST = frozenset({"syncStateNotFound", "SyncStateNotFound", "resyncRequired"})


async def get(
    http: httpx.AsyncClient,
    access_token: str,
    where: str,
    params: Json | None = None,
    *,
    prefer: str = "",
) -> Json:
    """Graph's answer at `where` (a path, or a link Graph gave); `prefer` adds to the Prefer
    header (`outlook.timezone="UTC"`). Raises ProviderError."""
    response = await fetch(http, access_token, where, params, prefer=prefer)
    if response.is_error:
        raise provider_error("Microsoft", response)
    return response.json()


async def fetch(
    http: httpx.AsyncClient,
    access_token: str,
    where: str,
    params: Json | None,
    *,
    prefer: str = "",
) -> httpx.Response:
    """GET a Graph path, or a link Graph gave (a next or delta link), which must be Graph's own.
    Raises ProviderError for any other link."""
    url = where if where.startswith("https://") else GRAPH + where
    if not url.startswith(f"{GRAPH}/"):
        raise ProviderError("failed", "Microsoft gave Atlas a link it doesn't trust.")
    preferred = [prefer] if prefer else []
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Prefer": ", ".join([*preferred, 'IdType="ImmutableId"', f"odata.maxpagesize={PAGE}"]),
    }
    return await http.get(url, params=params, headers=headers)


def sync_lost(response: httpx.Response) -> bool:
    """Whether Graph answered that it no longer honours the delta link asked."""
    return response.status_code == 410 or _code(response) in _SYNC_LOST


def _code(response: httpx.Response) -> str:
    """The error code Graph answered with; "" when none."""
    try:
        body: object = response.json()
    except ValueError:
        return ""
    error = cast(Json, body).get("error") if isinstance(body, dict) else None
    return str(cast(Json, error).get("code", "")) if isinstance(error, dict) else ""
