"""A site that blocks the cloud computer is reported on the step and counted per site per day and
route: Cloudflare's check, a CAPTCHA, or the page itself refused (403, 429)."""

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from cloud_computer.browser_reading import Reading
from cloud_computer.browser_references import References
from tests.conftest import ASKER, Recorded, local_proxy, service_on


@pytest.fixture
def service(tmp_path: Path) -> Iterator[TestClient]:
    with service_on(tmp_path) as client:
        yield client


def open_page(service: TestClient, url: str) -> dict[str, object]:
    return service.post("/browser/navigate", json={"url": url, **ASKER}).json()


@pytest.mark.parametrize(
    ("page", "challenge"),
    [
        ("/cloudflare.html", {"kind": "cloudflare", "detail": "Just a moment..."}),
        ("/captcha.html", {"kind": "captcha", "detail": "reCAPTCHA"}),
        ("/shown-captcha.html", {"kind": "captcha", "detail": "reCAPTCHA"}),
        ("/refuses-403", {"kind": "refused", "detail": "HTTP 403"}),
        ("/refuses-429", {"kind": "refused", "detail": "HTTP 429"}),
    ],
)
def test_each_kind_of_challenge_is_reported_with_the_page(
    service: TestClient, pages: str, page: str, challenge: dict[str, str]
) -> None:
    assert open_page(service, f"{pages}{page}")["challenge"] == {**challenge, "route": "cloud"}


def test_an_ordinary_page_has_no_challenge(service: TestClient, pages: str) -> None:
    assert open_page(service, f"{pages}/pricing.html")["challenge"] is None


def test_a_captcha_nobody_sees_is_no_challenge(service: TestClient, pages: str) -> None:
    assert open_page(service, f"{pages}/invisible-captcha.html")["challenge"] is None


@pytest.mark.parametrize("surface", ["widget", "frame", "nested"])
def test_a_captcha_hidden_by_its_ancestors_is_not_a_human_challenge(
    service: TestClient, pages: str, surface: str
) -> None:
    for style in ["visibility:hidden", "opacity:0", ""]:
        query = urlencode({"surface": surface, "style": style})
        page = open_page(service, f"{pages}/captcha-visibility.html?{query}")
        expected = None if style else {"kind": "captcha", "detail": "reCAPTCHA", "route": "cloud"}
        assert page["challenge"] == expected, (surface, style, page)


def test_challenges_are_counted_per_site_per_day(service: TestClient, pages: str) -> None:
    open_page(service, f"{pages}/cloudflare.html")
    open_page(service, f"{pages}/pricing.html")
    open_page(service, f"{pages}/cloudflare.html")
    open_page(service, f"{pages}/refuses-403")
    service.post("/browser/snapshot", json=ASKER)

    counts = service.get("/challenges").json()

    [day] = counts["days"]
    met = {day: {"127.0.0.1": {"cloudflare": 2, "refused": 1}}}
    assert counts == {"days": met, "routes": {"cloud": met}, "outcomes": {}}


def test_each_challenge_is_counted_with_the_route_it_was_met_on(tmp_path: Path, pages: str) -> None:
    with service_on(tmp_path, proxy=local_proxy(Recorded("mac"))) as service:
        open_page(service, f"{pages}/cloudflare.html")
        open_page(service, f"{pages}/refuses-429")
        counts = service.get("/challenges").json()

    [day] = counts["days"]
    met = {day: {"127.0.0.1": {"cloudflare": 1, "refused": 1}}}
    assert counts == {"days": met, "routes": {"mac": met}, "outcomes": {}}


def test_challenges_counted_before_routes_were_met_on_the_cloud_route(tmp_path: Path) -> None:
    met = {"2026-10-20": {"example.com": {"captcha": 3}}}
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / "challenges.json").write_text(json.dumps({"days": met}))

    with service_on(tmp_path) as service:
        counts = service.get("/challenges").json()

    assert counts == {"days": met, "routes": {"cloud": met}, "outcomes": {}}


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("akamai", {"kind": "bot_wall", "detail": "Akamai"}),
        ("aws_waf", {"kind": "bot_wall", "detail": "AWS WAF"}),
        ("datadome", {"kind": "bot_wall", "detail": "DataDome"}),
        ("fastly", {"kind": "bot_wall", "detail": "Fastly"}),
        ("f5_asm", {"kind": "bot_wall", "detail": "F5-ASM"}),
        ("siteground", {"kind": "bot_wall", "detail": "SiteGround"}),
        ("generic_access_denied", {"kind": "bot_wall", "detail": "Access Denied"}),
        ("login_gate", {"kind": "login_wall", "detail": "Sign in to Acme"}),
    ],
)
def test_bot_wall_and_login_wall_gates_are_detected_passively(
    service: TestClient, pages: str, kind: str, expected: dict[str, str]
) -> None:
    page = open_page(service, f"{pages}/block-wall.html?kind={kind}")
    assert page["challenge"] == {**expected, "route": "cloud"}


def test_normal_article_with_sign_in_nav_and_block_words_is_not_flagged(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/block-wall.html?kind=normal_article")
    assert page["challenge"] is None


def test_read_page_text_surfaces_challenge_on_a_blocked_page(
    service: TestClient, pages: str
) -> None:
    open_page(service, f"{pages}/block-wall.html?kind=akamai")

    read = service.post("/browser/read", json=ASKER)

    assert read.status_code == 200, read.text
    assert read.json()["challenge"] == {"kind": "bot_wall", "detail": "Akamai", "route": "cloud"}


def test_summary_returns_no_challenge_when_navigating_page_cannot_be_evaluated(
    tmp_path: Path,
) -> None:
    class _NavigatingPage:
        async def get_url(self) -> str:
            return "https://example.com/next"

        async def get_title(self) -> str:
            return "Next"

        async def evaluate(self, _script: str, *_args: str) -> str:
            raise RuntimeError("Execution context was destroyed.")

    class _Session:
        def __init__(self) -> None:
            self._calls = 0

        async def get_current_page(self) -> _NavigatingPage | None:
            self._calls += 1
            return None if self._calls == 1 else _NavigatingPage()

        async def get_browser_state_summary(self, *, include_screenshot: bool) -> Any:
            assert include_screenshot is False
            return SimpleNamespace(
                dom_state=None,
                page_info=None,
                url="https://example.com/start",
                title="Start",
            )

    async def _noop(*_args: Any) -> Any:
        return None

    reading = Reading(
        cast(Any, _Session()),
        5.0,
        _noop,
        _noop,
        _noop,
        _noop,
        References(tmp_path / "refs"),
    )

    page = asyncio.run(reading.summary())

    assert page.url == "https://example.com/next"
    assert page.title == "Next"
    assert page.challenge is None
