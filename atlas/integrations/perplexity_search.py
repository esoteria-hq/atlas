"""Perplexity's Search API, fast type, where Atlas's web search finds its results; pages and
pictures stay with Tavily (`atlas.integrations.tavily`, which holds this searcher and its cache;
docs/adr/2026-11-25-web-search-comes-from-perplexity-pages-and-pictures-from-tavily.md).

Every refusal is a `WebError` worded as Tavily's are, calling this "Atlas's web search";
`retryable` when trying later may get past it."""

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

import httpx

from atlas import config
from atlas.authority import check_research
from atlas.integrations.bounded_http import response as bounded_response
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_objects
from atlas.integrations.perplexity_monitors import BASE_URL, KEY_NAME
from atlas.integrations.tavily import Found, TimeRange, WebAdmission, WebError

_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
# Perplexity's passages run longer than Tavily's, so each is cut to about Tavily's longest.
SNIPPET_CHARS = 1_500
_MAX_TOKENS_PER_PAGE = 512
_ENDS_A_WORD = re.compile(r"\s+\S*$")


@dataclass(frozen=True)
class Searched:
    """What one search found, best first, and what it was charged (the `usage` a search's
    evidence carries)."""

    results: list[Found]
    usage: dict[str, Any]


class PerplexitySearch:
    """Web search through Perplexity's Search API, with the server's key."""

    def __init__(self, key: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = httpx.AsyncClient(
            base_url=BASE_URL,
            timeout=_TIMEOUT,
            transport=transport,
            headers={"Authorization": f"Bearer {key}"},
        )
        self._account: Callable[[int], WebAdmission] | None = None

    async def search(
        self, query: str, *, limit: int, time_range: TimeRange | None = None
    ) -> Searched:
        """The results of one fast search, each passage cut to `SNIPPET_CHARS` at a word, each
        result's publication date its `published`. Perplexity has no news topic, so a search of
        news is an ordinary search. A search Perplexity answered is charged one request; one it
        refused (a 429 among them) nothing; one that never answered stays uncertain."""
        body: dict[str, Any] = {
            "query": query,
            "max_results": limit,
            "search_type": "fast",
            "max_tokens_per_page": _MAX_TOKENS_PER_PAGE,
        }
        if time_range is not None:
            body["search_recency_filter"] = time_range
        policy = config.execution_policy()
        admission = self._account(1) if self._account else None
        rate_usd = admission.rate_usd if admission else policy.perplexity_search_usd
        rate_date = admission.rate_date if admission else policy.perplexity_price_date
        charged: float | None = None
        try:
            response = await self._request(body)
            charged = 1.0 if response.status_code == 200 else 0.0
            answer = _answer(response)
        finally:
            if admission:
                admission.settle(charged)
        usage = {
            "unit": "request",
            "reserved_units": 1,
            "actual_units": 1,
            "status": "known",
            "rate_usd": rate_usd,
            "rate_date": rate_date,
            "estimated_usd": rate_usd,
            "actual_usd": rate_usd,
        }
        return Searched([_found(each) for each in json_objects(answer.get("results"))], usage)

    async def aclose(self) -> None:
        await self._http.aclose()

    def account(self, admission: Callable[[int], WebAdmission]) -> None:
        self._account = admission

    async def _request(self, body: dict[str, Any]) -> httpx.Response:
        try:
            check_research()
            async with asyncio.timeout(30):
                return await bounded_response(
                    self._http, self._http.build_request("POST", "/search", json=body)
                )
        except (httpx.TimeoutException, TimeoutError):
            raise WebError(
                "Atlas's web search didn't answer in time. Try again in a moment.", retryable=True
            ) from None
        except ProviderError as error:
            raise WebError(str(error)) from None
        except httpx.HTTPError:
            raise WebError(
                "Atlas couldn't reach its web search. Try again in a moment.", retryable=True
            ) from None


_UNREADABLE = "Atlas couldn't read its web search's answer. Try again in a moment."


def perplexity_search_from_config() -> PerplexitySearch | None:
    """Perplexity's search with the server's key; None without one."""
    key = config.secret(KEY_NAME)
    return PerplexitySearch(key) if key else None


def trimmed(text: str, most: int = SNIPPET_CHARS) -> str:
    """`text` whole when it fits in `most` characters, else cut at the last word that fits,
    ending "…"."""
    if len(text) <= most:
        return text
    cut = text[: most - 1]
    shorter = _ENDS_A_WORD.sub("", cut)
    return (shorter or cut).rstrip() + "…"


def _answer(response: httpx.Response) -> dict[str, Any]:
    if response.status_code != 200:
        raise WebError(
            _refusal(response.status_code),
            retryable=response.status_code == 429 or response.status_code >= 500,
            status=response.status_code,
        )
    try:
        answer: object = response.json()
    except ValueError:
        raise WebError(_UNREADABLE) from None
    if not isinstance(answer, dict):
        raise WebError(_UNREADABLE)
    return cast(dict[str, Any], answer)


def _refusal(status: int) -> str:
    match status:
        case 401 | 403:
            return (
                "Atlas's web search refused its key, so web search is off until it's fixed on "
                "Atlas's server. Tell the user that's on Atlas's side."
            )
        case 402:
            return (
                "Atlas's web search has used all its credits. Tell the user that's on Atlas's "
                "side, and answer from what you already have."
            )
        case 429:
            return "Atlas is searching the web too often. Wait a minute, then try again."
        case 400 | 422:
            return "The web search refused the request: check the search term and time range."
        case _:
            return f"Atlas's web search had a problem (HTTP {status}). Try again in a moment."


def _found(result: dict[str, Any]) -> Found:
    published = result.get("date")
    return Found(
        title=str(result.get("title") or ""),
        url=str(result.get("url") or ""),
        snippet=trimmed(str(result.get("snippet") or "")),
        published=str(published) if published else None,
    )
