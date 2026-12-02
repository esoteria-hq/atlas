"""Notion REST requests, confined to its API, with explicit read and write failure semantics."""

from typing import Any
from uuid import UUID

import httpx

from atlas.integrations.errors import ProviderError, retry_after
from atlas.integrations.json_shapes import json_object
from atlas.integrations.notion import API, VERSION


def item_id(value: str) -> str:
    """A Notion UUID; refuse paths and URLs before constructing an API address."""
    try:
        return str(UUID(value))
    except ValueError as error:
        raise ProviderError(
            "failed", "Give a Notion page, block or data-source UUID from a search."
        ) from error


async def request(
    http: httpx.AsyncClient,
    token: str,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    *,
    writing: bool = False,
) -> dict[str, Any]:
    """Call only a fixed Notion API path. Mutations must set `writing=True` so uncertain
    outcomes fail without retry; reads may retry busy responses through Reach. Raises
    ProviderError for refusals, connectivity and unreadable responses.
    """
    try:
        response = await http.request(
            method,
            API + path,
            headers={"Authorization": f"Bearer {token}", "Notion-Version": VERSION},
            json=body,
        )
    except httpx.HTTPError as error:
        words = (
            "Couldn't confirm the change. Check Notion before retrying."
            if writing
            else "Notion didn't answer."
        )
        raise ProviderError("failed", words, uncertain=writing) from error
    status = response.status_code
    if status == 401:
        raise ProviderError("token_refused", "Notion no longer accepts Atlas's sign-in.")
    if status == 429 or (status in (503, 504, 529) and not writing):
        raise ProviderError("rate_limited", "Notion is busy.", retry_after=retry_after(response))
    if status == 403:
        raise ProviderError(
            "not_allowed",
            (
                "Notion hasn't allowed Atlas this operation. Check the connection's "
                "content capabilities."
            ),
        )
    if status == 404:
        raise ProviderError(
            "not_found", "The Notion item isn't shared with Atlas, or no longer exists."
        )
    try:
        answer = json_object(response.json())
    except ValueError as error:
        words = (
            "Couldn't confirm the change. Check Notion before retrying."
            if writing
            else "Notion sent an unreadable answer."
        )
        raise ProviderError("failed", words, uncertain=writing) from error
    if response.is_error:
        if writing and status >= 500:
            raise ProviderError(
                "failed",
                "Couldn't confirm the change. Check Notion before retrying.",
                uncertain=True,
            )
        raise ProviderError("failed", f"Notion refused the request ({answer.get('code', status)}).")
    if not answer:
        raise ProviderError(
            "failed",
            "Couldn't confirm the change. Check Notion before retrying."
            if writing
            else "Notion sent an empty answer.",
            uncertain=writing,
        )
    return answer
