"""Scripted fake of Tavily's search and extract APIs, served to the engine's client in-process.

The fake is an httpx transport, like the pretend Google: `fake.client(clock)` is the engine's
`Tavily` on it, and `fake.requests` records every request in order (its path and body). Made
with a `searcher` (the fake Perplexity's, `tests/fakes/fake_perplexity.py`), its client sends
searches without pictures there, as a server with a Perplexity key does.

    fake.found("acme pricing", Found("Acme pricing", "https://acme.com/pricing", "Team: $40"))
    fake.page("https://acme.com/pricing", "# Pricing\\n…")
    fake.pictures("golden gate", FoundPicture("https://img.example/gg.jpg", "The bridge", None))

A search answers the results scripted for its query (none otherwise); reading pages answers each
scripted page's text, and Tavily's failure for any other. `fake.refuse_next(status, detail)`
answers the next request with that status; with `fake.down` set, every request fails to connect.
A request without the fake's key (`KEY`) is refused as Tavily refuses it (401).
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

import httpx

from atlas.integrations.perplexity_search import PerplexitySearch
from atlas.integrations.tavily import Found, FoundPicture, Tavily

KEY = "tvly-test-key"


@dataclass(frozen=True)
class Recorded:
    path: str
    body: dict[str, Any]


class FakeTavily(httpx.AsyncBaseTransport):
    def __init__(self, searcher: PerplexitySearch | None = None) -> None:
        self.searcher = searcher
        self.requests: list[Recorded] = []
        self.down = False
        self.responding: Callable[[], None] | None = None
        self._found: dict[str, list[Found]] = {}
        self._pictures: dict[str, list[FoundPicture]] = {}
        self._pages: dict[str, str] = {}
        self._refusals: list[tuple[int, object]] = []

    def client(self, clock: Any) -> Tavily:
        """The engine's Tavily on this fake, with the fake's key, on the run's clock."""
        return Tavily(KEY, transport=self, clock=clock, searcher=self.searcher)

    def found(self, query: str, *results: Found) -> None:
        self._found[query] = list(results)

    def pictures(self, query: str, *pictures: FoundPicture) -> None:
        """What a search for `query` with include_images answers: each picture on its page's
        result when it names one, the rest in the answer's own `images`."""
        self._pictures[query] = list(pictures)

    def page(self, url: str, text: str) -> None:
        self._pages[url] = text

    def refuse_next(self, status: int, detail: object = "refused") -> None:
        self._refusals.append((status, detail))

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self.responding:
            callback, self.responding = self.responding, None
            callback()
        if self.down:
            raise httpx.ConnectError("Connection refused", request=request)
        body: dict[str, Any] = json.loads(request.content)
        self.requests.append(Recorded(request.url.path, body))
        if request.headers.get("authorization") != f"Bearer {KEY}":
            return _answer(401, {"detail": {"error": "Unauthorized: missing or invalid API key."}})
        if self._refusals:
            status, detail = self._refusals.pop(0)
            return _answer(status, {"detail": detail})
        if request.url.path == "/search":
            return _answer(200, self._search(body))
        if request.url.path == "/extract":
            return _answer(200, self._extract(body))
        return _answer(404, {"detail": "Not Found"})

    def _search(self, body: dict[str, Any]) -> dict[str, Any]:
        found = self._found.get(body["query"], [])[: body.get("max_results", 10)]
        results: list[dict[str, Any]] = []
        for each in found:
            result: dict[str, Any] = {
                "title": each.title,
                "url": each.url,
                "content": each.snippet,
                "score": 0.9,
            }
            if each.published:
                result["published_date"] = each.published
            results.append(result)
        answer: dict[str, Any] = {"query": body["query"], "results": results, "response_time": 0.4}
        if body.get("include_images"):
            pictures = self._pictures.get(body["query"], [])
            described = bool(body.get("include_image_descriptions"))
            shown = partial(_shown, described=described)
            for result in results:
                result["images"] = [shown(p) for p in pictures if p.page == result["url"]]
            answer["images"] = [shown(p) for p in pictures if p.page is None]
        return answer

    def _extract(self, body: dict[str, Any]) -> dict[str, Any]:
        urls: list[str] = body["urls"]
        return {
            "results": [
                {"url": url, "raw_content": self._pages[url]} for url in urls if url in self._pages
            ],
            "failed_results": [
                {"url": url, "error": "Failed to fetch url"}
                for url in urls
                if url not in self._pages
            ],
            "response_time": 1.2,
        }


def _shown(picture: FoundPicture, *, described: bool) -> object:
    """A picture as Tavily gives it: with its description when asked for, else its address."""
    return {"url": picture.url, "description": picture.description} if described else picture.url


def _answer(status: int, body: object) -> httpx.Response:
    return httpx.Response(status, json=body)
