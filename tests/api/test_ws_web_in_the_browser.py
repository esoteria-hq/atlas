"""With no web search key and a browser to drive (Atlas's Chrome on a self-hosted Atlas), WebSearch
searches DuckDuckGo's HTML results in that browser and WebFetch reads the page there as Markdown;
with a key, Tavily answers first as it always has and the browser hears nothing."""

from urllib.parse import parse_qs, quote, urlencode, urlsplit

import pytest

from atlas.integrations.cloud_computer_types import Challenge
from atlas.integrations.tavily import KEY_NAME, Found
from atlas.tools import web_in_the_browser
from atlas.tools.untrusted import FROM_THE_WEB
from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import permitted_capabilities, run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_tavily import KEY, FakeTavily

NEWS = "https://www.anthropic.com/news"
CAREERS = "https://www.anthropic.com/careers"


def _redirect(address: str) -> str:
    return f"https://duckduckgo.com/l/?uddg={quote(address, safe='')}&rut=5f1e"


# What browser-use's find_elements answers on DuckDuckGo's HTML results.
FOUND = "\n".join(
    [
        'Found 6 elements matching ".result__a, .result__snippet":',
        "",
        '[0] <a> "Claude for Work - Try It Today" {class="result__a",'
        ' href="https://duckduckgo.com/y.js?ad_domain=example.com&u3=x"} (0 children)',
        '[1] <a> "Sponsored: the AI for teams." {class="result__snippet",'
        ' href="https://duckduckgo.com/y.js?ad_domain=example.com&u3=x"} (0 children)',
        f'[2] <a> "Newsroom \\ Anthropic" {{class="result__a", href="{_redirect(NEWS)}"}}'
        " (0 children)",
        '[3] <a> "Product updates, research and announcements from Anthropic."'
        f' {{class="result__snippet", href="{_redirect(NEWS)}"}} (1 children)',
        f'[4] <a> "Careers \\ Anthropic" {{class="result__a", href="{_redirect(CAREERS)}"}}'
        " (0 children)",
        '[5] <a> "Join us in building safe AI."'
        f' {{class="result__snippet", href="{_redirect(CAREERS)}"}} (0 children)',
    ]
)
_ITS_ROUTES = ("/browser/", "/parked/", "/tasks/")


@pytest.fixture(autouse=True)
def atlas_chrome() -> None:
    name_atlas_chrome()


def _search_page(fake: FakeCloudComputer, query: str) -> str:
    address = "https://html.duckduckgo.com/html/?" + urlencode({"q": query})
    fake.page(address, title=f"{query} at DuckDuckGo", snapshot="results")
    fake.action_results["/browser/find"] = {"text": FOUND}
    return address


def test_without_a_key_the_web_tools_are_offered_through_the_browser(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    offered = set(permitted_capabilities(fake_openai, rpc))

    assert {"WebSearch", "WebFetch"} <= offered


def test_a_cloud_computer_with_no_key_is_offered_neither_as_before(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    name_cloud_computer()

    offered = set(permitted_capabilities(fake_openai, rpc))

    assert not {"WebSearch", "WebFetch"} & offered


def test_websearch_reads_duckduckgos_results_in_the_browser_leaving_out_its_ads(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _search_page(fake_cloud_computer, "anthropic news")

    called = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "anthropic news"})

    assert called.result["results"] == [
        {
            "title": "Newsroom \\ Anthropic",
            "url": NEWS,
            "snippet": "Product updates, research and announcements from Anthropic.",
        },
        {
            "title": "Careers \\ Anthropic",
            "url": CAREERS,
            "snippet": "Join us in building safe AI.",
        },
    ]
    assert called.result["untrusted"] == FROM_THE_WEB
    navigate, find = fake_cloud_computer.asked()
    assert navigate.path == "/browser/navigate"
    assert parse_qs(urlsplit(str(navigate.body["url"])).query) == {"q": ["anthropic news"]}
    assert find.path == "/browser/find"
    assert find.body["selector"] == ".result__a, .result__snippet"
    assert "href" in find.body["attributes"]
    assert [
        r.path for r in fake_cloud_computer.requests if not r.path.startswith(_ITS_ROUTES)
    ] == []


def test_websearch_returns_at_most_the_results_asked_for(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _search_page(fake_cloud_computer, "anthropic")

    called = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "anthropic", "max_results": 1})

    assert [each["url"] for each in called.result["results"]] == [NEWS]


def test_a_search_page_that_asks_for_a_check_says_so_plainly(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    address = _search_page(fake_cloud_computer, "anthropic")
    fake_cloud_computer.page(
        address,
        title="DuckDuckGo",
        snapshot="",
        challenge=Challenge("captcha", "DuckDuckGo asks to confirm this isn't a bot."),
    )

    called = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "anthropic"})

    assert "DuckDuckGo asks to confirm this isn't a bot." in called.result["error"]
    assert "/browser/find" not in fake_cloud_computer.paths()


def test_webfetch_reads_the_page_in_the_browser_as_markdown(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.page("https://acme.test/", title="Acme", snapshot="Acme")

    called = run_tool(fake_openai, rpc, "WebFetch", {"url": "https://acme.test/"})

    [page] = called.result["pages"]
    assert page["url"] == "https://acme.test/"
    assert page["text"] == "# Acme\n$40"
    assert called.result["untrusted"] == FROM_THE_WEB
    assert fake_cloud_computer.paths() == ["/browser/navigate", "/browser/read"]


def test_a_page_the_browser_cant_open_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    called = run_tool(fake_openai, rpc, "WebFetch", {"url": "https://nowhere.test/"})

    assert "No page could be read" in called.result["error"]
    assert "ERR_NAME_NOT_RESOLVED" in called.result["error"]


def test_with_a_key_tavily_answers_first_and_the_browser_hears_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    fake_tavily: FakeTavily,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(KEY_NAME, KEY)
    fake_tavily.found("anthropic news", Found("Newsroom", NEWS, "From Anthropic."))

    called = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "anthropic news"})

    assert [each["url"] for each in called.result["results"]] == [NEWS]
    assert fake_cloud_computer.requests == []


def test_websearch_in_browser_uses_an_isolated_task_so_the_chats_tab_is_untouched(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _search_page(fake_cloud_computer, "isolated check")

    called = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "isolated check"})

    assert [each["url"] for each in called.result["results"]] == [NEWS, CAREERS]
    navigate, _find = fake_cloud_computer.asked()
    assert str(navigate.body["task_id"]).endswith(":web-search")
    assert str(navigate.body["session_id"]).endswith(":web-search")


def test_screenshot_works_on_atlas_chrome_by_publishing_the_browser_picture(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.showing("https://acme.test/", title="Acme Pricing", snapshot="Acme")

    called = run_tool(fake_openai, rpc, "Screenshot", {})

    assert "error" not in called.result
    assert called.result["capture_type"] == "viewport_screenshot"
    assert called.result["file"]["name"] == "acme-pricing-screenshot.jpg"
    assert called.result["file"]["id"] in called.result["message"]


def test_screenshot_on_atlas_chrome_falls_back_to_page_screenshot_when_title_is_blank(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.showing("https://acme.test/", title="   ", snapshot="Acme")

    called = run_tool(fake_openai, rpc, "Screenshot", {})

    assert "error" not in called.result
    assert called.result["file"]["name"] == "page-screenshot.jpg"


def test_atlas_chrome_prompt_and_visual_rules_explain_browser_screenshots() -> None:
    from atlas.harness.chat_sections import FILES_AND_VISUALS
    from atlas.harness.computer_sections import ATLAS_CHROME

    assert "Screenshot" in ATLAS_CHROME
    assert "Screenshot" in FILES_AND_VISUALS
    assert "Atlas's browser" in FILES_AND_VISUALS or "browser" in FILES_AND_VISUALS


def test_duckduckgo_redirect_unwrapping_rejects_lookalike_hosts() -> None:
    lookalike = f"https://evilduckduckgo.com/l/?uddg={quote(NEWS, safe='')}"
    subdomain = f"https://html.duckduckgo.com/l/?uddg={quote(NEWS, safe='')}"
    found = "\n".join(
        [
            f'[0] <a> "Lookalike" {{class="result__a", href="{lookalike}"}} (0 children)',
            f'[1] <a> "Subdomain" {{class="result__a", href="{subdomain}"}} (0 children)',
        ]
    )

    results = web_in_the_browser.parsed(found)

    assert [r.url for r in results] == [lookalike, NEWS]
