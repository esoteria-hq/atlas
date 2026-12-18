"""The admin link (connection.invite): a user who can't connect a finance app themselves sends
their finance admin a link to the gateway, `/connect/<profile>.<random>`, good for seven days."""

import getpass
import logging
import re
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.finance_chat import query, switch_finance
from tests.api.rpc import Rpc, RpcError
from tests.credential_files import files_holding
from tests.fakes.clock import MovableClock
from tests.fakes.fake_stripe import AUTHORIZE_URL, CLIENT_ID, FakeStripe, StripeAccount

ACME = StripeAccount("acct_acme", "Finance@Acme.com", "Acme Inc")
RETURN = "http://testserver/oauth/callback"
LINK = re.compile(r"http://testserver/connect/([a-z][a-z0-9-]*)\.([0-9a-f]{64})")
EXPIRED = "This link expired or was already used. Start again from Atlas."
SEVEN_DAYS = timedelta(days=7)


@pytest.fixture(autouse=True)
def acme(fake_stripe: FakeStripe) -> FakeStripe:
    switch_finance(stripe=True, brex=True)
    fake_stripe.add_account(ACME)
    return fake_stripe


def invite(rpc: Rpc, provider: str = "stripe") -> dict[str, object]:
    return rpc.call("connection.invite", {"provider": provider})


def link_parts(url: object) -> tuple[str, str]:
    match = LINK.fullmatch(str(url))
    assert match, url
    return match[1], match[2]


def path_of(url: object) -> str:
    return urlsplit(str(url)).path


def open_link(browser: TestClient, url: object) -> str:
    response = browser.get(path_of(url), follow_redirects=False)
    assert response.status_code == 303, response.text
    return response.headers["location"]


def stripe_tile(rpc: Rpc) -> dict[str, object]:
    return next(c for c in rpc.call("connector.list")["connectors"] if c["id"] == "stripe")


def test_the_admin_link_starts_a_fresh_sign_in_and_the_connection_records_who_signed_in(
    rpc: Rpc, browser: TestClient, fake_stripe: FakeStripe, clock: MovableClock
) -> None:
    sent = invite(rpc)
    consent = open_link(browser, sent["url"])
    page = browser.get("/oauth/callback", params=fake_stripe.returned(consent, ACME)).text

    assert sent["expires_at"] == (clock.now + SEVEN_DAYS).timestamp()
    parts = urlsplit(consent)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == AUTHORIZE_URL
    profile, _ = link_parts(sent["url"])
    assert query(consent)["client_id"] == CLIENT_ID
    assert query(consent)["redirect_uri"] == RETURN
    assert re.fullmatch(rf"v1\.{profile}\.[0-9a-f]{{64}}", query(consent)["state"])
    assert "finance@acme.com is connected" in page
    [connection] = stripe_tile(rpc)["connections"]  # pyright: ignore[reportUnknownVariableType, reportGeneralTypeIssues] - the tile is untyped JSON
    assert (connection["address"], connection["connected_by"]) == (
        "finance@acme.com",
        "finance@acme.com",
    )


def test_a_self_hosted_atlas_s_link_and_its_sign_in_name_nobody_and_still_connect(
    rpc: Rpc, browser: TestClient, fake_stripe: FakeStripe
) -> None:
    sent = invite(rpc)
    consent = open_link(browser, sent["url"])
    page = browser.get("/oauth/callback", params=fake_stripe.returned(consent, ACME)).text

    profile, _ = link_parts(sent["url"])
    assert profile == "atlas" != getpass.getuser()
    assert re.fullmatch(r"v1\.atlas\.[0-9a-f]{64}", query(consent)["state"])
    assert "finance@acme.com is connected" in page


def test_an_admin_link_opens_once_a_minimum_desktop_version_is_set(
    rpc: Rpc, browser: TestClient, fake_stripe: FakeStripe
) -> None:
    sent = invite(rpc)
    with paths.config_file().open("a") as config:
        config.write("desktop:\n  min_version: 0.5.0\n")

    consent = open_link(browser, sent["url"])

    parts = urlsplit(consent)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == AUTHORIZE_URL


def test_only_the_links_hash_is_kept_and_no_log_holds_it(
    rpc: Rpc,
    browser: TestClient,
    fake_stripe: FakeStripe,
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)

    sent = invite(rpc)
    consent = open_link(browser, sent["url"])
    browser.get("/oauth/callback", params=fake_stripe.returned(consent, ACME))

    _, secret = link_parts(sent["url"])
    assert files_holding(isolated_home, secret) == []
    # The test's own browser (Starlette's test client, on httpx2) logs every address it opens.
    engine_logs = [r.getMessage() for r in caplog.records if r.name != "httpx2"]
    assert engine_logs
    assert [line for line in engine_logs if secret in line] == []


def test_a_link_works_until_seven_days_have_passed(
    rpc: Rpc, browser: TestClient, clock: MovableClock
) -> None:
    sent = invite(rpc)
    clock.now += SEVEN_DAYS - timedelta(minutes=1)
    open_link(browser, sent["url"])
    clock.now += timedelta(minutes=1)

    late = browser.get(path_of(sent["url"]), follow_redirects=False)

    assert (late.status_code, EXPIRED in late.text) == (400, True)


def test_a_sign_in_begun_before_the_link_expired_connects_within_its_own_hour(
    rpc: Rpc, browser: TestClient, fake_stripe: FakeStripe, clock: MovableClock
) -> None:
    sent = invite(rpc)
    clock.now += SEVEN_DAYS - timedelta(minutes=1)
    consent = open_link(browser, sent["url"])
    clock.now += timedelta(minutes=59)

    page = browser.get("/oauth/callback", params=fake_stripe.returned(consent, ACME)).text

    assert "finance@acme.com is connected to your colleague's Atlas." in page


def test_opening_a_link_twice_before_anyone_signs_in_still_works(
    rpc: Rpc, browser: TestClient, fake_stripe: FakeStripe
) -> None:
    """A chat app or mail scanner may fetch the link before the admin does."""
    sent = invite(rpc)
    open_link(browser, sent["url"])

    consent = open_link(browser, sent["url"])
    page = browser.get("/oauth/callback", params=fake_stripe.returned(consent, ACME)).text

    assert "finance@acme.com is connected to your colleague's Atlas." in page


def test_a_link_that_connected_once_connects_no_more(
    rpc: Rpc, browser: TestClient, fake_stripe: FakeStripe
) -> None:
    sent = invite(rpc)
    first, second = open_link(browser, sent["url"]), open_link(browser, sent["url"])
    browser.get("/oauth/callback", params=fake_stripe.returned(first, ACME))

    late = browser.get("/oauth/callback", params=fake_stripe.returned(second, ACME))
    again = browser.get(path_of(sent["url"]), follow_redirects=False)

    assert (late.status_code, EXPIRED in late.text) == (400, True)
    assert (again.status_code, EXPIRED in again.text) == (400, True)
    assert len(stripe_tile(rpc)["connections"]) == 1  # pyright: ignore[reportArgumentType] - the tile is untyped JSON


@pytest.mark.parametrize(
    "made_up",
    [
        "/connect/mallory.{random}",
        "/connect/{profile}." + "ab" * 32,
        "/connect/{profile}.short",
        "/connect/{profile}",
    ],
)
def test_a_link_this_profile_didnt_make_gets_the_expired_link_page(
    rpc: Rpc, browser: TestClient, made_up: str
) -> None:
    profile, random = link_parts(invite(rpc)["url"])

    response = browser.get(made_up.format(profile=profile, random=random), follow_redirects=False)

    assert response.status_code == 400
    assert response.text == browser.get("/oauth/callback").text


def test_a_rep_who_connects_themselves_is_shown_without_connected_by(
    rpc: Rpc, browser: TestClient, fake_stripe: FakeStripe
) -> None:
    url = rpc.call("connection.start", {"provider": "stripe"})["url"]
    browser.get("/oauth/callback", params=fake_stripe.returned(url, ACME))

    [connection] = stripe_tile(rpc)["connections"]  # pyright: ignore[reportUnknownVariableType, reportGeneralTypeIssues] - the tile is untyped JSON
    assert connection["connected_by"] is None


def test_stripe_takes_an_admin_link_and_a_connector_the_rep_connects_themselves_doesnt(
    rpc: Rpc,
) -> None:
    connectors = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}
    with pytest.raises(RpcError) as refused:
        invite(rpc, "brex")

    assert (connectors["stripe"]["admin_invite"], connectors["brex"]["admin_invite"]) == (
        True,
        False,
    )
    assert "Brex doesn't take an admin link: connect it yourself." in str(refused.value)


@pytest.mark.parametrize("fake_stripe", [False], indirect=True)
def test_without_esoterias_stripe_app_there_is_no_admin_link(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        invite(rpc)

    assert stripe_tile(rpc)["admin_invite"] is False
    assert "Stripe isn't set up on this Atlas server yet." in str(refused.value)


def test_a_link_for_stripe_switched_off_since_says_so_to_the_admin(
    rpc: Rpc, browser: TestClient
) -> None:
    sent = invite(rpc)
    switch_finance(stripe=False)

    opened = browser.get(path_of(sent["url"]), follow_redirects=False)

    assert (opened.status_code, "Stripe isn't switched on for this Atlas." in opened.text) == (
        200,
        True,
    )


def test_an_expired_admin_link_never_links_to_the_web_app(
    rpc: Rpc, browser: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from atlas.api import self_hosted_web

    monkeypatch.setattr(self_hosted_web, "web_dist_dir", lambda: tmp_path)
    profile, _ = link_parts(invite(rpc)["url"])

    response = browser.get(f"/connect/{profile}." + "ab" * 32, follow_redirects=False)

    assert response.status_code == 400
    assert EXPIRED in response.text
    assert "href='/app'" not in response.text
    assert "Return to Atlas" not in response.text
