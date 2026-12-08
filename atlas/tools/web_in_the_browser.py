"""WebSearch and WebFetch through Atlas's Chrome, for a self-hosted Atlas with no web search key: a
search opens DuckDuckGo's HTML results (which answer a plain browser with no key) and reads them
with the browser's find; a page is opened and read as Markdown."""

import asyncio
import logging
import re
from dataclasses import dataclass, replace
from urllib.parse import parse_qs, urlencode, urlsplit
from weakref import WeakValueDictionary

from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_types import Asker, Page
from atlas.tools.cloud_computer_asks import STOPPED, Stopped, ask_cloud_computer
from atlas.tools.registry import ToolContext

logger = logging.getLogger(__name__)
_BROWSER = "Atlas's Chrome"

SEARCH_PAGE = "https://html.duckduckgo.com/html/"
# A result's title and its snippet, in the page's order; `class` tells which is which.
_RESULTS = ".result__a, .result__snippet"
# DuckDuckGo's own time filter for each of WebSearch's time ranges.
_SINCE = {"day": "d", "week": "w", "month": "m", "year": "y"}
# One element as the service prints browser-use's find: `[0] <a> "text" {k="v"} (0 children)`.
_ELEMENT = re.compile(
    r'^\[\d+\] <[^>]+>(?: "(?P<text>.*?)")?(?: \{(?P<attrs>.*)\})? \(\d+ children\)$'
)
_ATTRIBUTE = re.compile(r'([\w-]+)="(.*?)"(?:, |$)')
# The browser reads only the page in front, and a step's web reads run at once.
_FRONT_TABS: WeakValueDictionary[str | None, asyncio.Lock] = WeakValueDictionary()


@dataclass(frozen=True)
class Result:
    title: str
    url: str
    snippet: str


@dataclass(frozen=True)
class ReadPage:
    """A page read in the browser: its Markdown, or why it couldn't be read."""

    url: str
    text: str | None = None
    error: str | None = None

    def metadata(self) -> dict[str, str]:
        return {"provider": _BROWSER}


class Unread(Exception):
    """The search couldn't be read, in words for the model."""


def _search_asker(asker: Asker) -> Asker:
    """An isolated background browser task for web search/fetch so DuckDuckGo never overwrites
    the chat's visible right-side browser tab or collides with computerUse."""
    if not asker.task_id:
        return asker
    return replace(
        asker,
        session_id=f"{asker.session_id}:web-search",
        task_id=f"{asker.task_id}:web-search",
    )


async def search(
    query: str, most: int, time_range: str | None, context: ToolContext
) -> list[Result]:
    """DuckDuckGo's results for `query`, at most `most`, ads left out. Unread with why when the
    browser can't reach them, the page asks for a check, or the user pressed Stop."""
    address = f"{SEARCH_PAGE}?" + urlencode(
        {"q": query, **({"df": _SINCE[time_range]} if time_range in _SINCE else {})}
    )

    async def found(computer: CloudComputer, asker: Asker) -> tuple[Page, str]:
        isolated = _search_asker(asker)
        async with _front_tab(isolated):
            try:
                page = await computer.navigate(address, isolated)
                if page.challenge is not None:
                    return page, ""
                body = {
                    "selector": _RESULTS,
                    "attributes": ["class", "href"],
                    "most": min(200, 4 * most + 10),
                }
                return page, await computer.browser.found("find", body, isolated)
            finally:
                if isolated is not asker:
                    await computer.release(isolated.session_id)

    try:
        page, text = await ask_cloud_computer(context, found)
    except CloudComputerError as error:
        raise Unread(f"The web search in {_BROWSER} failed: {error}") from error
    except Stopped:
        raise Unread(STOPPED) from None
    if page.challenge is not None:
        raise Unread(
            f"DuckDuckGo showed {_BROWSER} a check ({page.challenge.kind}) instead of its "
            f"results, so this search couldn't be read: {page.challenge.detail.rstrip('.')}. Try "
            "again later, or open the page with a computerUse Subagent."
        )
    results = parsed(text)[:most]
    logger.info("a web search went through %s: %d results", _BROWSER, len(results))
    return results


def parsed(found: str) -> list[Result]:
    """The results in what find printed of DuckDuckGo's page: each title's address is the
    `uddg` of DuckDuckGo's redirect, an ad's (`duckduckgo.com/y.js`) and its snippet left out."""
    results: list[Result] = []
    ad = False
    for line in found.splitlines():
        element = _ELEMENT.match(line.strip())
        if element is None:
            continue
        attrs = dict(_ATTRIBUTE.findall(element["attrs"] or ""))
        classes = attrs.get("class", "").split()
        text = element["text"] or ""
        if "result__a" in classes:
            url = _address(attrs.get("href", ""))
            ad = url is None
            if url is not None:
                results.append(Result(text, url, ""))
        elif "result__snippet" in classes and results and not ad and not results[-1].snippet:
            last = results[-1]
            results[-1] = Result(last.title, last.url, text)
    return results


def _address(href: str) -> str | None:
    parts = urlsplit(href)
    if parts.path == "/y.js":
        return None
    if parts.hostname and (
        parts.hostname == "duckduckgo.com" or parts.hostname.endswith(".duckduckgo.com")
    ):
        href = parse_qs(parts.query).get("uddg", [""])[0]
        parts = urlsplit(href)
    return href if parts.scheme in ("http", "https") and parts.hostname else None


def _front_tab(asker: Asker) -> asyncio.Lock:
    tab = _FRONT_TABS.get(asker.task_id)
    if tab is None:
        tab = _FRONT_TABS[asker.task_id] = asyncio.Lock()
    return tab


async def read(urls: list[str], context: ToolContext) -> list[ReadPage]:
    """Each page opened in the browser and read as Markdown (its first part), in the order
    asked; one that can't be opened, asks for a check or has no text says why."""
    pages: list[ReadPage] = []
    for url in urls:
        try:
            pages.append(await _read(url, context))
        except CloudComputerError as error:
            pages.append(ReadPage(url, error=str(error)))
        except Stopped:
            pages.append(ReadPage(url, error=STOPPED))
    return pages


async def _read(url: str, context: ToolContext) -> ReadPage:
    async def opened(computer: CloudComputer, asker: Asker) -> tuple[Page, dict[str, object]]:
        isolated = _search_asker(asker)
        async with _front_tab(isolated):
            try:
                page = await computer.navigate(url, isolated)
                if page.challenge is not None:
                    return page, {}
                return page, await computer.browser.read_page(isolated)
            finally:
                if isolated is not asker:
                    await computer.release(isolated.session_id)

    page, answer = await ask_cloud_computer(context, opened)
    if page.challenge is not None:
        detail = page.challenge.detail.rstrip(".")
        return ReadPage(
            url,
            error=f"The page showed a check ({page.challenge.kind}) instead of itself: {detail}. "
            "Open it with a computerUse Subagent to get past it.",
        )
    markdown = str(answer.get("markdown") or "").strip()
    if not markdown:
        return ReadPage(url, error="The page opened but holds no text to read.")
    return ReadPage(str(answer.get("url") or url), text=markdown)
