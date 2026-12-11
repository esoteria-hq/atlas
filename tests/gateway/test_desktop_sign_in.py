"""The desktop app signing in through the user's browser (RFC 8252): the website signs the user in,
the user says yes for that computer, the browser takes a one-time code to the app's loopback
address, and the app trades it, with its PKCE verifier, for its own desktop Device's key."""

import base64
import hashlib
import html
import re
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas.api.contracts.account import DesktopTokenResult
from tests.gateway.servers import WEBSITE, Server, account_id, bearer
from tests.gateway.test_sign_in import sign_in

VERIFIER = "v" * 64
CHALLENGE = (
    base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
)
BACK = "http://127.0.0.1:53111/atlas-signed-in"


def authorize_path(**overrides: str) -> str:
    query = {"challenge": CHALLENGE, "return": BACK, "state": "s-1", "name": "Priya's MacBook"}
    return "/desktop/authorize?" + urlencode({**query, **overrides})


@pytest.fixture
def signed_in(server: Server) -> tuple[Server, TestClient]:
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    accounts.set_email(account_id(accounts, "alice"), "priya@acme.com")
    browser = server.website()
    sign_in(browser, server)
    return server, browser


def said_yes(browser: TestClient) -> dict[str, str]:
    """The user says yes on the confirm page; the query the browser takes to the loopback."""
    page = browser.get(authorize_path())
    assert page.status_code == 200
    assert "Priya&#x27;s MacBook" in page.text or "Priya's MacBook" in page.text
    yes = browser.post(
        "/desktop/authorize",
        data={"challenge": CHALLENGE, "return": BACK, "state": "s-1", "name": "Priya's MacBook"},
        headers={"Origin": WEBSITE},
    )
    assert yes.status_code == 303, yes.text
    location = urlsplit(yes.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == BACK
    return {k: v[0] for k, v in parse_qs(location.query).items()}


def trade(server: Server, code: str, verifier: str = VERIFIER, back: str = BACK):
    return server.gateway().post(
        "/desktop/token", data={"code": code, "verifier": verifier, "return": back}
    )


def test_a_browser_not_signed_in_signs_in_first_and_comes_back(server: Server) -> None:
    answer = server.website().get(authorize_path())

    assert answer.status_code == 303
    location = urlsplit(answer.headers["location"])
    assert location.path == "/sign-in"
    assert parse_qs(location.query)["next"] == [authorize_path()]


def test_the_app_naming_a_provider_goes_straight_to_it(server: Server) -> None:
    answer = server.website().get(authorize_path(provider="google"))

    location = urlsplit(answer.headers["location"])
    assert (answer.status_code, location.path) == (303, "/sign-in/google")
    assert parse_qs(location.query)["next"] == [authorize_path(provider="google")]


def test_a_provider_that_isnt_one_goes_to_the_sign_in_page(server: Server) -> None:
    answer = server.website().get(authorize_path(provider="../evil"))

    assert urlsplit(answer.headers["location"]).path == "/sign-in"


def test_the_sign_in_page_carries_where_to_go_next_to_each_provider(server: Server) -> None:
    page = server.website().get("/sign-in", params={"next": authorize_path()})

    hrefs = [html.unescape(h) for h in re.findall(r"href='(/sign-in/google[^']*)'", page.text)]
    [google] = hrefs
    assert parse_qs(urlsplit(google).query)["next"] == [authorize_path()]


def test_the_app_gets_its_own_desktop_key_named_for_the_computer(
    signed_in: tuple[Server, TestClient],
) -> None:
    server, browser = signed_in
    back = said_yes(browser)

    traded = trade(server, back["code"])

    assert back["state"] == "s-1"
    assert traded.status_code == 200
    key = DesktopTokenResult.model_validate(traded.json()).key
    seen = server.gateway().get("/whoami/device", headers=bearer(key)).json()
    assert (seen["profile"], seen["kind"], seen["device"]) == (
        "alice",
        "desktop",
        traded.json()["device_id"],
    )
    labels = {
        d.kind: d.label for d in server.accounts().devices(account_id(server.accounts(), "alice"))
    }
    assert labels["desktop"] == "Priya's MacBook"


def test_a_code_works_once(signed_in: tuple[Server, TestClient]) -> None:
    server, browser = signed_in
    code = said_yes(browser)["code"]

    assert trade(server, code).status_code == 200
    assert trade(server, code).status_code == 400


def test_a_code_needs_the_apps_own_verifier(signed_in: tuple[Server, TestClient]) -> None:
    server, browser = signed_in
    code = said_yes(browser)["code"]

    assert trade(server, code, verifier="w" * 64).status_code == 400
    assert trade(server, code).status_code == 400  # a wrong try uses it up


def test_a_code_goes_back_only_to_the_address_it_was_made_for(
    signed_in: tuple[Server, TestClient],
) -> None:
    server, browser = signed_in
    code = said_yes(browser)["code"]

    assert trade(server, code, back="http://127.0.0.1:9/elsewhere").status_code == 400


def test_a_code_is_traded_within_five_minutes(signed_in: tuple[Server, TestClient]) -> None:
    server, browser = signed_in
    code = said_yes(browser)["code"]
    server.wall[0] += 301

    assert trade(server, code).status_code == 400


@pytest.mark.parametrize(
    "back",
    [
        "https://evil.example/atlas-signed-in",
        "http://evil.example:53111/atlas-signed-in",
        "http://127.0.0.1.evil.example:53111/x",
        "http://localhost:53111/atlas-signed-in",
    ],
)
def test_only_the_apps_own_loopback_address_is_a_way_back(
    signed_in: tuple[Server, TestClient], back: str
) -> None:
    _, browser = signed_in

    assert browser.get(authorize_path(**{"return": back})).status_code == 400


def test_saying_yes_from_another_site_is_refused(signed_in: tuple[Server, TestClient]) -> None:
    _, browser = signed_in
    form = {"challenge": CHALLENGE, "return": BACK, "state": "s-1", "name": "Priya's MacBook"}

    answer = browser.post(
        "/desktop/authorize", data=form, headers={"Origin": "https://evil.example"}
    )

    assert answer.status_code == 403


def test_signing_in_on_the_way_lands_back_on_the_computers_yes(server: Server) -> None:
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    accounts.set_email(account_id(accounts, "alice"), "priya@acme.com")
    browser = server.website()

    first = browser.get(authorize_path())
    page = browser.get(first.headers["location"])
    [google] = [html.unescape(h) for h in re.findall(r"href='(/sign-in/google[^']*)'", page.text)]
    start = browser.get(google)
    code, state = server.issuers.authorize(start.headers["location"])
    back = browser.get("/sign-in/return", params={"code": code, "state": state})

    assert back.headers["location"] == authorize_path()
    assert "Sign in to Atlas on Priya" in browser.get(back.headers["location"]).text
