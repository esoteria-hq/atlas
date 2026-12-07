"""`fixture free-search` (scripted): the run's Atlas browses in Atlas's Chrome (the pretend cloud
computer stands in for it) with no web search key, so the next chat asked `WORDS` searches
DuckDuckGo in that browser, reads the page it found, then answers. Where the engine reads a page
with a plain request first (`atlas.integrations.plain_pages`), that request reaches a synthetic
site of its own; on a branch without it, the page opens in the browser."""

import os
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
_TEXT = "".join(
    f"<p>The team tier is $42 a seat a month from January, and covers partner {n}.</p>"
    for n in range(12)
)
_HTML = f"<html><body><h1>Northwind partner pricing</h1>{_TEXT}</body></html>"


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


def switch_on(model: FakeOpenAI, computer: FakeCloudComputer) -> dict[str, object]:
    # Atlas's Chrome in place of the cloud computer: the engine keeps the client it was handed.
    paths.cloud_computer_key().unlink(missing_ok=True)
    name_atlas_chrome()
    os.environ.pop(KEY_NAME, None)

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

    def asked(body: dict[str, object]) -> bool:
        return bool(body.get("tools")) and WORDS in str(body.get("input"))

    model.reply(ToolCall("WebSearch", {"search_term": QUERY}), when=asked)
    model.reply(ToolCall("WebFetch", {"url": PAGE}), when=asked)
    model.reply(say("The team tier is $42 a seat a month from January.", end_turn=True), when=asked)
    return {"queued": "free-search", "words": WORDS, "found": PAGE, "read_by": read_by}
