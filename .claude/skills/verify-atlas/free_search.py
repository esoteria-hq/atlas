"""`fixture free-search` (scripted): the run's Atlas browses in Atlas's Chrome (the pretend cloud
computer stands in for it) with no web search key, so the next chat asked `WORDS` searches
DuckDuckGo in that browser, reads the page it found, then answers. Where the engine reads a page
with a plain request first (`atlas.integrations.plain_pages`), that request reaches a synthetic
site of its own; on a branch without it, the page opens in the browser.

Where Settings › Search exists (`atlas.integrations.search_providers`), every cloud provider
answers from a stand-in that takes only `GOOD_KEY` (Exa's: no prefix) and refuses any other key
as the real ones do (HTTP 401); with Exa picked, the same chat searches and reads the page there.
Run it once per chat: each run queues one chat's answers."""

import os
from typing import Protocol
from urllib.parse import quote, urlencode

import httpx
from card_tour import say  # beside this file, on the script's path

from atlas import paths
from atlas.integrations.tavily import KEY_NAME
from tests.api.cloud_computers import name_atlas_chrome
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

WORDS = "Search the web for Northwind's partner pricing"
QUERY = "Northwind partner pricing"
PAGE = "https://northwind-partners.example/partner-pricing"
GOOD_KEY = "exa-verify-key-that-works"
_TEXT = "".join(
    f"<p>The team tier is $42 a seat a month from January, and covers partner {n}.</p>"
    for n in range(12)
)
_HTML = f"<html><body><h1>Northwind partner pricing</h1>{_TEXT}</body></html>"


class Scripted(Protocol):
    """What this fixture uses of the engine fixture."""

    model: FakeOpenAI

    def pretend_computer(self) -> FakeCloudComputer: ...


def _found() -> str:
    """What the browser's find answers on DuckDuckGo's HTML results: the one page."""
    redirect = f"https://duckduckgo.com/l/?uddg={quote(PAGE, safe='')}&rut=5f1e"
    return "\n".join(
        [
            'Found 2 elements matching ".result__a, .result__snippet":',
            "",
            f'[0] <a> "Northwind Partners: partner pricing" {{class="result__a",'
            f' href="{redirect}"}} (0 children)',
            f'[1] <a> "Team tier pricing for partners." {{class="result__snippet",'
            f' href="{redirect}"}} (0 children)',
        ]
    )


def _site(request: httpx.Request) -> httpx.Response:
    if str(request.url) == PAGE:
        return httpx.Response(200, text=_HTML, headers={"content-type": "text/html"})
    return httpx.Response(404, text="Not found")


def _provider(request: httpx.Request) -> httpx.Response:
    """Every cloud provider's API: 401 for any key but GOOD_KEY; Exa's search finds the page and
    its contents read it, as Exa's API reference shapes them."""
    given = request.headers.get("x-api-key") or request.headers.get("authorization", "")
    if given.removeprefix("Bearer ") != GOOD_KEY:
        return httpx.Response(401, json={"error": "Invalid API key"})
    text = "Northwind partner pricing. The team tier is $42 a seat a month from January."
    match request.url.path:
        case "/search":
            found = {"title": "Northwind Partners: partner pricing", "url": PAGE, "text": text}
            return httpx.Response(200, json={"results": [found]})
        case "/contents":
            statuses = [{"id": PAGE, "status": "success"}]
            return httpx.Response(
                200, json={"results": [{"url": PAGE, "text": text}], "statuses": statuses}
            )
    return httpx.Response(404, json={"error": "Not found"})


def switch_on(fixture: Scripted) -> dict[str, object]:
    # Atlas's Chrome in place of the cloud computer: the engine keeps the client it was handed.
    paths.cloud_computer_key().unlink(missing_ok=True)
    name_atlas_chrome()
    os.environ.pop(KEY_NAME, None)

    computer = fixture.pretend_computer()
    search = "https://html.duckduckgo.com/html/?" + urlencode({"q": QUERY})
    computer.page(search, title=f"{QUERY} at DuckDuckGo", snapshot="results")
    computer.action_results["/browser/find"] = {"text": _found()}
    computer.page(PAGE, title="Northwind partner pricing", snapshot=_TEXT)
    read_by = "Atlas's Chrome"
    try:
        from atlas.integrations import plain_pages
    except ImportError:
        pass
    else:
        plain_pages.transport = lambda: httpx.MockTransport(_site)
        read_by = plain_pages.PROVIDER
    try:
        from atlas.integrations import search_providers
    except ImportError:
        pass
    else:
        search_providers.transport = lambda: httpx.MockTransport(_provider)

    def asked(body: dict[str, object]) -> bool:
        return bool(body.get("tools")) and WORDS in str(body.get("input"))

    model = fixture.model
    model.reply(ToolCall("WebSearch", {"search_term": QUERY}), when=asked)
    model.reply(ToolCall("WebFetch", {"url": PAGE}), when=asked)
    model.reply(say("The team tier is $42 a seat a month from January.", end_turn=True), when=asked)
    return {"queued": "free-search", "words": WORDS, "found": PAGE, "read_by": read_by}
