"""The website as the gateway serves it: its page to a signed-in browser, sign-in to anyone else,
its files to anyone (they are the app's code, nothing of the user's)."""

from pathlib import Path

import pytest

from tests.gateway.servers import Server, account_id


@pytest.fixture
def built(server: Server, tmp_path: Path) -> Server:
    """A website build as `bun run web:build` writes it."""
    root = tmp_path / "web"
    (root / "web").mkdir(parents=True)
    (root / "web" / "index.html").write_text("<!doctype html><div id='root'></div>")
    (root / "assets").mkdir()
    (root / "assets" / "index-abc123.js").write_text("console.log('atlas')")
    (root / "pcm-capture.js").write_text("// worklet")
    (tmp_path / "secret.txt").write_text("not the website's")
    server.website_root = root
    return server


def signed_in(server: Server):
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    _, key = accounts.add_device(account_id(accounts, "alice"), "website", "Chrome on a Mac")
    browser = server.website()
    browser.cookies.set("__Host-atlas", key, domain="atlas.esoteria.ai")
    return browser


def test_a_signed_in_browser_gets_the_page_fresh_and_locked_down(built: Server) -> None:
    page = signed_in(built).get("/")

    assert page.status_code == 200
    assert "<div id='root'>" in page.text
    assert page.headers["cache-control"] == "no-cache"
    policy = page.headers["content-security-policy"]
    assert "default-src 'self'" in policy
    assert "script-src 'self'" in policy
    assert "connect-src 'self' wss://atlas.esoteria.ai" in policy
    assert "frame-ancestors 'none'" in policy
    # Continue to payment posts /plan/start, which Chrome lets redirect only where this allows.
    assert "form-action 'self' https://checkout.stripe.com" in policy
    assert page.headers["x-content-type-options"] == "nosniff"


def test_stripes_card_box_is_let_in_only_once_a_publishable_key_is_set(built: Server) -> None:
    before = signed_in(built).get("/").headers["content-security-policy"]
    built.publishable_key = "pk_test_atlas"
    after = signed_in(built).get("/").headers["content-security-policy"]

    assert "js.stripe.com" not in before and "api.stripe.com" not in before
    assert "script-src 'self' https://js.stripe.com https://*.js.stripe.com" in after
    assert (
        "frame-src 'self' blob: https://js.stripe.com https://*.js.stripe.com https://hooks.stripe.com"
        in after
    )
    assert "connect-src 'self' wss://atlas.esoteria.ai https://api.stripe.com" in after
    assert "img-src 'self' data: blob: https://*.stripe.com" in after


def test_anyone_else_goes_to_sign_in(built: Server) -> None:
    answer = built.website().get("/")

    assert (answer.status_code, answer.headers["location"]) == (303, "/sign-in")


def test_the_websites_files_are_served_to_anyone_assets_for_good(built: Server) -> None:
    browser = built.website()

    script = browser.get("/web/assets/index-abc123.js")
    worklet = browser.get("/web/pcm-capture.js")

    assert script.text == "console.log('atlas')"
    assert "javascript" in script.headers["content-type"]
    assert "immutable" in script.headers["cache-control"]
    assert worklet.text == "// worklet"
    assert "immutable" not in worklet.headers["cache-control"]


@pytest.mark.parametrize(
    "path", ["/web/../secret.txt", "/web/%2e%2e/secret.txt", "/web/", "/web/nope.js"]
)
def test_nothing_outside_the_build_is_served(built: Server, path: str) -> None:
    answer = built.website().get(path)

    assert answer.status_code in (401, 404)
    assert "not the website's" not in answer.text


def test_a_server_without_the_website_says_so(server: Server, tmp_path: Path) -> None:
    server.website_root = tmp_path / "missing"

    assert signed_in(server).get("/").status_code == 404


def test_a_browser_not_signed_in_comes_back_to_the_card_step_after_signing_in(
    built: Server,
) -> None:
    page = built.website().get("/?card=1")

    assert (page.status_code, page.headers["location"]) == (303, "/sign-in?next=%2F%3Fcard%3D1")
