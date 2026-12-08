"""On a self-hosted Atlas with no web search key, WebFetch reads a page with one plain web request
first, as a person's browser would ask for it but naming Atlas, and opens it in Atlas's Chrome only
when the page needs a browser: robots.txt keeps Atlas out, the site blocks the request or asks for
a sign-in, or what came back is too short to be the page."""

import asyncio
import time

import httpx
import pytest

from atlas.integrations import plain_pages
from tests.api.cloud_computers import name_atlas_chrome
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

PRICING = "https://acme.test/pricing"
ARTICLE = (
    "<html><head><title>Acme pricing</title><script>track()</script></head><body>"
    "<nav>Home · Blog</nav><h1>Acme pricing</h1>"
    + "".join(
        f"<p>The Team plan costs $40 a seat a month and includes feature {n} for every seat.</p>"
        for n in range(12)
    )
    + "</body></html>"
)


class PlainWeb:
    """The web as the engine's own requests reach it: each page's answer by address, robots.txt
    allowing everything unless set, and every request kept."""

    def __init__(self) -> None:
        self.pages: dict[str, httpx.Response] = {}
        self.robots: dict[str, str] = {}
        self.requests: list[httpx.Request] = []

    def page(self, url: str, html: str, status: int = 200, **headers: str) -> None:
        self.pages[url] = httpx.Response(
            status, text=html, headers={"content-type": "text/html; charset=utf-8", **headers}
        )

    def serve(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/robots.txt":
            robots = self.robots.get(request.url.host)
            return httpx.Response(404) if robots is None else httpx.Response(200, text=robots)
        return self.pages.get(str(request.url), httpx.Response(404, text="Not found"))

    def asked(self) -> list[str]:
        return [str(request.url) for request in self.requests]


@pytest.fixture(autouse=True)
def atlas_chrome() -> None:
    name_atlas_chrome()


@pytest.fixture
def plain_web(monkeypatch: pytest.MonkeyPatch) -> PlainWeb:
    web = PlainWeb()
    monkeypatch.setattr(plain_pages, "transport", lambda: httpx.MockTransport(web.serve))
    return web


def test_a_page_is_read_with_one_plain_request_naming_atlas_and_the_browser_hears_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    plain_web: PlainWeb,
) -> None:
    plain_web.page(PRICING, ARTICLE)

    called = run_tool(fake_openai, rpc, "WebFetch", {"url": PRICING})

    [page] = called.result["pages"]
    assert page["url"] == PRICING
    assert "# Acme pricing" in page["text"]
    assert "The Team plan costs $40 a seat a month" in page["text"]
    assert "track()" not in page["text"]
    assert page["provider"] == "a plain web request"
    assert plain_web.asked() == ["https://acme.test/robots.txt", PRICING]
    assert all("Atlas" in r.headers["user-agent"] for r in plain_web.requests)
    assert fake_cloud_computer.requests == []


@pytest.mark.parametrize(
    ("robots", "answer", "html"),
    [
        ("User-agent: Atlas\nDisallow: /\n", 200, ARTICLE),
        (None, 403, "<html><body>Forbidden</body></html>"),
        (
            None,
            200,
            "<html><head><title>Just a moment...</title></head><body>Checking your browser"
            " before accessing acme.test. Enable JavaScript and cookies to continue."
            "</body></html>",
        ),
        (None, 200, "<html><body><div id='root'></div><script>render()</script></body></html>"),
        (
            None,
            200,
            "<html><body><form><input type='password' name='p'></form>Sign in to continue"
            "</body></html>",
        ),
    ],
    ids=["robots-keeps-atlas-out", "blocked", "a-check", "built-by-scripts", "a-sign-in"],
)
def test_a_page_only_a_browser_gets_is_opened_in_atlas_chrome(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    plain_web: PlainWeb,
    robots: str | None,
    answer: int,
    html: str,
) -> None:
    if robots is not None:
        plain_web.robots["acme.test"] = robots
    plain_web.page(PRICING, html, status=answer)
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot="Acme")

    called = run_tool(fake_openai, rpc, "WebFetch", {"url": PRICING})

    [page] = called.result["pages"]
    assert page["provider"] == "Atlas's Chrome"
    assert page["text"]
    assert fake_cloud_computer.paths() == ["/browser/navigate", "/browser/read"]
    if robots is not None:
        assert plain_web.asked() == ["https://acme.test/robots.txt"]


def test_a_page_the_site_says_isnt_there_is_not_opened_in_the_browser(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    plain_web: PlainWeb,
) -> None:
    called = run_tool(fake_openai, rpc, "WebFetch", {"url": "https://acme.test/gone"})

    assert "no such page (404)" in called.result["error"]
    assert fake_cloud_computer.requests == []


def test_pages_read_at_once_keep_their_order_and_only_the_one_needing_it_opens_the_browser(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    plain_web: PlainWeb,
) -> None:
    plain_web.page(PRICING, ARTICLE)
    plain_web.page("https://acme.test/app", "<html><body><div id='app'></div></body></html>")
    fake_cloud_computer.page("https://acme.test/app", title="Acme app", snapshot="Acme")

    called = run_tool(fake_openai, rpc, "WebFetch", {"urls": ["https://acme.test/app", PRICING]})

    browser, plain = called.result["pages"]
    assert browser["provider"] == "Atlas's Chrome"
    assert (plain["url"], plain["provider"]) == (PRICING, "a plain web request")
    navigate, _ = fake_cloud_computer.asked()
    assert navigate.body["url"] == "https://acme.test/app"


def test_a_long_page_slow_to_turn_into_markdown_is_still_read_plainly(
    monkeypatch: pytest.MonkeyPatch, plain_web: PlainWeb
) -> None:
    plain_web.page(PRICING, ARTICLE)
    monkeypatch.setattr(plain_pages, "_SECONDS", 0.2)

    def slowly(body: bytes, charset: str | None) -> str:
        time.sleep(0.4)
        return "The Team plan costs $40 a seat a month. " * 30

    monkeypatch.setattr(plain_pages, "_markdown", slowly)

    read = asyncio.run(plain_pages.read(PRICING))

    assert isinstance(read, plain_pages.Read)


def test_a_site_too_slow_to_answer_says_so_and_goes_to_the_browser(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def never(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(1)
        return httpx.Response(200, text=ARTICLE)

    monkeypatch.setattr(plain_pages, "transport", lambda: httpx.MockTransport(never))
    monkeypatch.setattr(plain_pages, "_SECONDS", 0.1)

    read = asyncio.run(plain_pages.read(PRICING))

    assert read == plain_pages.NeedsBrowser(PRICING, "the site took more than 0.1 s to answer")


@pytest.mark.parametrize("answer", [503, None], ids=["server-error", "no-answer"])
def test_a_robots_txt_that_couldnt_be_read_keeps_atlas_out_of_that_read_alone(
    monkeypatch: pytest.MonkeyPatch, answer: int | None
) -> None:
    down = True

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/robots.txt":
            return httpx.Response(200, text=ARTICLE, headers={"content-type": "text/html"})
        if not down:
            return httpx.Response(404)
        if answer is None:
            raise httpx.ConnectError("no route to the site")
        return httpx.Response(answer)

    monkeypatch.setattr(plain_pages, "transport", lambda: httpx.MockTransport(site))

    first = asyncio.run(plain_pages.read(PRICING))
    down = False
    second = asyncio.run(plain_pages.read(PRICING))

    assert first == plain_pages.NeedsBrowser(PRICING, "robots.txt keeps Atlas out")
    assert isinstance(second, plain_pages.Read)


def test_a_public_article_with_a_hidden_login_modal_is_read_plainly(
    plain_web: PlainWeb,
) -> None:
    page_with_modal = (
        "<html><body><header><form hidden><input type='password' name='pw'></form></header>"
        "<h1>Public Pricing Guide</h1>"
        + "".join(
            f"<p>Paragraph {n}: Detailed public product pricing and documentation text.</p>"
            for n in range(30)
        )
        + "</body></html>"
    )
    plain_web.page(PRICING, page_with_modal)

    read = asyncio.run(plain_pages.read(PRICING))

    assert isinstance(read, plain_pages.Read)
    assert "Public Pricing Guide" in read.text
