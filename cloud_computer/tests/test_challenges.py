"""A site that blocks the cloud computer is reported on the step and counted per site per day and
route: Cloudflare's check, a CAPTCHA, or the page itself refused (403, 429)."""

import json
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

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
    # bbc.com carries reCAPTCHA's ad frame; Atlas asked the user to take over a news page.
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
    service.post("/browser/snapshot", json=ASKER)  # the same page read again isn't counted again

    counts = service.get("/challenges").json()

    [day] = counts["days"]  # the service's day, even past midnight UTC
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
