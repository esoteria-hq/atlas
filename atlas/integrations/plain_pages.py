"""A web page read with one plain request from the user's own computer, as Markdown: what a
self-hosted Atlas tries before it opens the page in Atlas's Chrome, which takes seconds where this
takes a fraction of one.

It asks as Atlas, by name (`USER_AGENT`), and only where the site's robots.txt lets Atlas in;
public https hosts only, every redirect too (`public_address.PublicOnly`), as Atlas's Chrome keeps
its pages off the user's network. Whatever a person's browser would have got that this can't
show (a site that refuses the request or asks for a check, a sign-in, a page its scripts build) is
`NeedsBrowser`, so the caller opens it in Atlas's Chrome instead."""

import asyncio
import io
import re
import time
from dataclasses import dataclass
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from atlas.integrations.public_address import PublicOnly
from atlas.integrations.web_pictures import USER_AGENT

PROVIDER = "a plain web request"
_SECONDS = 10.0
_MOST_BYTES = 4_000_000
# Less text than this is a page its scripts build, a check or a sign-in, not the page itself.
_LEAST_CHARS = 600
# A check's words count only on a short page; a password form only on a thin sign-in page, not an
# article whose header or footer embeds a hidden login modal.
_SHORT_CHARS = 5_000
_SIGN_IN_CHARS = 1_500
_ROBOTS_FOR = 60 * 60
_MOST_ROBOTS = 256
_CHECK = re.compile(
    r"just a moment|checking your browser|verify (that )?you are (a )?human|are you a robot|"
    r"captcha|access denied|enable javascript|javascript is (disabled|required)|"
    r"turn on javascript|unusual traffic",
    re.IGNORECASE,
)
_SIGN_IN = re.compile(r"/(log-?in|sign-?in|auth|sso|session)(/|$|\?)", re.IGNORECASE)
_PASSWORD = re.compile(rb"<input[^>]+type=[\"']?password", re.IGNORECASE)
_HTML = ("text/html", "application/xhtml+xml")
_TEXT = ("text/plain", "text/markdown")


@dataclass(frozen=True)
class Read:
    """The page's text as Markdown, at the address it ended at."""

    url: str
    text: str
    error: None = None

    def metadata(self) -> dict[str, str]:
        return {"provider": PROVIDER}


@dataclass(frozen=True)
class Missing:
    """The site says there is no such page (404 or 410): a browser would get the same."""

    url: str
    error: str
    text: None = None

    def metadata(self) -> dict[str, str]:
        return {"provider": PROVIDER}


@dataclass(frozen=True)
class NeedsBrowser:
    """A plain request couldn't get the page a browser would; `why`, for the log."""

    url: str
    why: str


type PlainRead = Read | Missing | NeedsBrowser

# Each site's robots.txt as last read, and when, by its scheme and host.
_robots: dict[str, tuple[float, RobotFileParser]] = {}


def transport() -> httpx.AsyncBaseTransport:
    """How a page is fetched: public https hosts only. A test stands in its own."""
    return PublicOnly()


async def read(url: str) -> PlainRead:
    """The page at `url`, read with a plain request; NeedsBrowser when only a browser would get
    it, Missing when the site says there's no such page. The time limit is the site's: turning a
    long page into Markdown afterwards doesn't count against it."""
    if urlsplit(url).scheme != "https":
        return NeedsBrowser(url, "plain requests go to https pages only")
    try:
        async with (
            asyncio.timeout(_SECONDS),
            httpx.AsyncClient(
                timeout=_SECONDS,
                follow_redirects=True,
                max_redirects=5,
                trust_env=False,
                transport=transport(),
                headers={"User-Agent": USER_AGENT},
            ) as http,
        ):
            if not await _allowed(http, url):
                return NeedsBrowser(url, "robots.txt keeps Atlas out")
            fetched = await _fetched(http, url)
    except (httpx.TimeoutException, TimeoutError):
        return NeedsBrowser(url, f"the site took more than {_SECONDS:g} s to answer")
    except httpx.HTTPError as error:
        return NeedsBrowser(url, f"the request failed: {str(error) or type(error).__name__}")
    return await _read(url, fetched) if isinstance(fetched, _Fetched) else fetched


@dataclass(frozen=True)
class _Fetched:
    ended: str
    kind: str
    body: bytes
    charset: str | None


async def _fetched(http: httpx.AsyncClient, url: str) -> _Fetched | Missing | NeedsBrowser:
    headers = {"Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.1"}
    async with http.stream("GET", url, headers=headers) as answer:
        if answer.status_code in (404, 410):
            return Missing(url, f"The site says there is no such page ({answer.status_code}).")
        if answer.status_code != 200:
            return NeedsBrowser(url, f"the site answered HTTP {answer.status_code}")
        kind = answer.headers.get("content-type", "").split(";")[0].strip().lower()
        if kind not in _HTML + _TEXT:
            return NeedsBrowser(url, f"it is {kind or 'no kind of page'}, not a web page")
        body = bytearray()
        async for chunk in answer.aiter_bytes():
            body += chunk
            if len(body) > _MOST_BYTES:
                return NeedsBrowser(url, "the page is too big to read plainly")
        return _Fetched(str(answer.url), kind, bytes(body), answer.charset_encoding)


async def _read(url: str, fetched: _Fetched) -> PlainRead:
    if _SIGN_IN.search(urlsplit(fetched.ended).path):
        return NeedsBrowser(url, "it sent Atlas to a sign-in")
    text = (
        await asyncio.to_thread(_markdown, fetched.body, fetched.charset)
        if fetched.kind in _HTML
        else fetched.body.decode(fetched.charset or "utf-8", errors="replace")
    ).strip()
    if len(text) < _SHORT_CHARS and _CHECK.search(text):
        return NeedsBrowser(url, "the site asked for a check")
    if len(text) < _SIGN_IN_CHARS and _PASSWORD.search(fetched.body):
        return NeedsBrowser(url, "the page asks to sign in")
    if len(text) < _LEAST_CHARS:
        return NeedsBrowser(url, f"only {len(text)} characters came back")
    return Read(fetched.ended, text)


def _markdown(body: bytes, charset: str | None) -> str:
    from markitdown import StreamInfo
    from markitdown.converters import HtmlConverter

    info = StreamInfo(mimetype="text/html", charset=charset)
    return HtmlConverter().convert(io.BytesIO(body), info).markdown


async def _allowed(http: httpx.AsyncClient, url: str) -> bool:
    """Whether the site's robots.txt lets Atlas read `url`. A robots.txt that doesn't exist (4xx)
    allows everything; one that can't be read (5xx, no answer) allows nothing, as RFC 9309 says,
    for this read only: a site down or a connection lost for a moment doesn't keep Atlas out for
    the hour a robots.txt read is kept."""
    parts = urlsplit(url)
    site = f"{parts.scheme}://{parts.netloc}"
    now = time.monotonic()  # real clock: a cache's freshness
    kept = _robots.get(site)
    if kept is None or now - kept[0] > _ROBOTS_FOR:
        try:
            answer = await http.get(f"{site}/robots.txt")
        except httpx.HTTPError:
            return False
        if answer.status_code >= 500:
            return False
        rules = RobotFileParser()
        rules.parse([] if answer.status_code >= 400 else answer.text.splitlines())
        _robots.pop(site, None)
        _robots[site] = kept = (now, rules)
        while len(_robots) > _MOST_ROBOTS:
            del _robots[next(iter(_robots))]
    return kept[1].can_fetch(USER_AGENT, url)
