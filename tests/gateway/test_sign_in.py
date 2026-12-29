"""Signing in to Atlas at the website with Google or Microsoft, as the user's browser does."""

import asyncio

import httpx as real_httpx
import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient
from joserfc.jwk import RSAKey
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect

from atlas import paths
from atlas.api import auth
from atlas.api.app import create_app
from atlas.gateway.openid import GOOGLE_DISCOVERY, OpenId, Provider, SignInRefused
from tests.fakes.fake_openid import PERSONAL_TENANT, google, microsoft
from tests.fakes.unix_server import serve_on_socket
from tests.gateway.servers import WEBSITE, Server, account_id, bearer


@pytest.fixture
def invited(server: Server) -> Server:
    """alice's Account is priya@acme.com, never signed in yet."""
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    accounts.set_email(account_id(accounts, "alice"), "priya@acme.com")
    return server


def sign_in(
    browser: TestClient, server: Server, provider: str = "google", path: str = ""
) -> httpx.Response:
    """The browser goes to the provider and comes back; the return's response."""
    start = browser.get(f"/sign-in/{provider}{path}")
    assert start.status_code == 302, start.text
    code, state = server.issuers.authorize(start.headers["location"])
    return browser.get("/sign-in/return", params={"code": code, "state": state})


def test_an_invited_email_signs_in_and_its_browser_reaches_the_profile(invited: Server) -> None:
    invited.issuers.who = google("Priya@Acme.com")
    browser = invited.website()

    back = sign_in(browser, invited)
    seen = browser.get("/whoami/device").json()

    assert (back.status_code, back.headers["location"]) == (303, "/")
    assert seen["profile"] == "alice"
    assert seen["authorization"] == "Bearer alice-token"
    assert seen["kind"] == "website"
    [device] = invited.accounts().devices(account_id(invited.accounts(), "alice"))
    assert seen["device"] == device.id


def test_the_cookie_is_secure_http_only_and_lax(invited: Server) -> None:
    back = sign_in(invited.website(), invited)

    [key_cookie] = [c for c in back.headers.get_list("set-cookie") if c.startswith("__Host-atlas=")]
    flags = {flag.strip().lower() for flag in key_cookie.split(";")[1:]}

    assert {"secure", "httponly", "samesite=lax", "path=/"} <= flags
    assert "max-age=7776000" in flags


def test_the_device_is_named_by_its_browser(invited: Server) -> None:
    browser = invited.website()
    browser.headers["User-Agent"] = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko)"
        " Chrome/141.0.0.0 Safari/537.36"
    )

    sign_in(browser, invited)

    assert [
        d.label for d in invited.accounts().devices(account_id(invited.accounts(), "alice"))
    ] == ["Chrome on a Mac"]


def test_signing_in_goes_back_to_the_page_it_was_asked_from(invited: Server) -> None:
    back = sign_in(invited.website(), invited, path="?next=/approvals")

    assert back.headers["location"] == "/approvals"


@pytest.mark.parametrize("target", ["https://evil.example/", "//evil.example/", "/\\evil.example"])
def test_signing_in_never_goes_off_the_website(invited: Server, target: str) -> None:
    back = sign_in(invited.website(), invited, path=f"?next={target}")

    assert back.headers["location"] == "/"


def test_a_google_email_google_hasnt_verified_is_refused(invited: Server) -> None:
    invited.issuers.who = google("priya@acme.com", email_verified=False)

    back = sign_in(invited.website(), invited)

    assert back.status_code == 403
    assert "didn't confirm your email" in back.text


def test_a_microsoft_work_email_microsoft_verified_signs_in(invited: Server) -> None:
    invited.issuers.who = microsoft("priya@acme.com", verified=True)
    browser = invited.website()

    assert sign_in(browser, invited, "microsoft").status_code == 303
    assert browser.get("/whoami").json()["profile"] == "alice"


@pytest.mark.parametrize("verified", [False, None])
def test_a_microsoft_email_its_tenant_typed_unverified_is_refused(
    invited: Server, verified: bool | None
) -> None:
    """nOAuth: any tenant's admin can type someone else's address as a user's email."""
    invited.issuers.who = microsoft("priya@acme.com", verified=verified)

    back = sign_in(invited.website(), invited, "microsoft")

    assert back.status_code == 403
    assert "didn't confirm your email" in back.text


def test_a_personal_microsoft_accounts_email_is_microsofts_own(invited: Server) -> None:
    invited.accounts().set_email(
        account_id(invited.accounts(), "alice"), "priya.example@outlook.com"
    )
    invited.issuers.who = microsoft("priya.example@outlook.com", tid=PERSONAL_TENANT, verified=None)

    assert sign_in(invited.website(), invited, "microsoft").status_code == 303


def test_a_microsoft_token_naming_another_tenants_issuer_is_refused(invited: Server) -> None:
    invited.issuers.who = microsoft(
        "priya@acme.com", iss="https://login.microsoftonline.com/someone-else/v2.0"
    )

    back = sign_in(invited.website(), invited, "microsoft")

    assert back.status_code == 400
    assert invited.accounts().devices(account_id(invited.accounts(), "alice")) == []


def test_later_sign_ins_follow_the_account_not_the_email(invited: Server) -> None:
    invited.issuers.who = google("priya@acme.com", sub="g-priya")
    sign_in(invited.website(), invited)
    invited.issuers.who = google("priya.shah@newco.com", sub="g-priya")

    back = sign_in(invited.website(), invited)

    assert back.status_code == 303


def test_another_google_account_with_the_email_cant_take_the_account(invited: Server) -> None:
    invited.issuers.who = google("priya@acme.com", sub="g-priya")
    sign_in(invited.website(), invited)
    invited.issuers.who = microsoft("priya@acme.com")

    back = sign_in(invited.website(), invited, "microsoft")

    assert back.status_code == 403
    assert "with the Google account it first used" in back.text


def test_a_return_brought_back_by_another_browser_is_refused(invited: Server) -> None:
    """Login CSRF: someone sends their own sign-in's return link to the user's browser."""
    start = invited.website().get("/sign-in/google")
    code, state = invited.issuers.authorize(start.headers["location"])

    back = invited.website().get("/sign-in/return", params={"code": code, "state": state})

    assert back.status_code == 400
    assert invited.accounts().devices(account_id(invited.accounts(), "alice")) == []


def test_a_state_works_once(invited: Server) -> None:
    browser = invited.website()
    start = browser.get("/sign-in/google")
    code, state = invited.issuers.authorize(start.headers["location"])
    cookie = browser.cookies.get("__Host-atlas-sign-in")
    assert browser.get("/sign-in/return", params={"code": code, "state": state}).status_code == 303

    browser.cookies.set("__Host-atlas-sign-in", cookie or "", domain="atlas.esoteria.ai")
    again = browser.get("/sign-in/return", params={"code": code, "state": state})

    assert again.status_code == 400


def test_a_sign_in_comes_back_within_ten_minutes(invited: Server) -> None:
    browser = invited.website()
    start = browser.get("/sign-in/google")
    code, state = invited.issuers.authorize(start.headers["location"])
    invited.wall[0] += 601

    back = browser.get("/sign-in/return", params={"code": code, "state": state})

    assert back.status_code == 400


def test_an_id_token_for_another_sign_in_is_refused(invited: Server) -> None:
    browser = invited.website()
    start = browser.get("/sign-in/google")
    code, state = invited.issuers.authorize(start.headers["location"], nonce="someone-elses")

    back = browser.get("/sign-in/return", params={"code": code, "state": state})

    assert back.status_code == 400


def test_a_website_key_works_only_as_the_cookie(invited: Server) -> None:
    browser = invited.website()
    sign_in(browser, invited)
    key = browser.cookies.get("__Host-atlas")
    assert key

    assert invited.gateway().get("/whoami", headers=bearer(key)).status_code == 401


def test_a_desktop_key_in_a_cookie_is_refused(invited: Server) -> None:
    _, key = invited.accounts().add_device(
        account_id(invited.accounts(), "alice"), "desktop", "Alice's MacBook"
    )
    browser = invited.website()
    browser.cookies.set("__Host-atlas", key, domain="atlas.esoteria.ai")

    assert browser.get("/whoami").status_code == 401


def test_a_change_from_another_site_is_refused_with_the_cookie(invited: Server) -> None:
    browser = invited.website()
    sign_in(browser, invited)
    body = b"hello"

    elsewhere = browser.post("/echo", content=body, headers={"Origin": "https://evil.example"})
    no_origin = browser.post("/echo", content=body)
    cross = browser.post(
        "/echo", content=body, headers={"Origin": WEBSITE, "Sec-Fetch-Site": "cross-site"}
    )
    own = browser.post(
        "/echo", content=body, headers={"Origin": WEBSITE, "Sec-Fetch-Site": "same-origin"}
    )

    assert (elsewhere.status_code, no_origin.status_code, cross.status_code) == (403, 403, 403)
    assert own.content == body


def test_a_socket_from_another_site_is_refused_with_the_cookie(invited: Server) -> None:
    browser = invited.website()
    sign_in(browser, invited)
    # The test client opens sockets at its own address, so the browser's cookie goes by hand.
    cookie = f"__Host-atlas={browser.cookies.get('__Host-atlas')}"

    with (
        pytest.raises(WebSocketDenialResponse) as refused,
        browser.websocket_connect(
            "/echo", headers={"Origin": "https://evil.example", "Cookie": cookie}
        ),
    ):
        pass
    with browser.websocket_connect(
        "/echo", headers={"Origin": WEBSITE, "Cookie": cookie}
    ) as socket:
        socket.send_text("hello")
        echoed = socket.receive_text()

    assert refused.value.status_code == 403
    assert echoed == "alice: hello"


def test_signing_out_ends_the_browsers_device(invited: Server) -> None:
    browser = invited.website()
    sign_in(browser, invited)

    out = browser.post("/sign-out", headers={"Origin": WEBSITE})

    assert (out.status_code, out.headers["location"]) == (303, "/sign-in")
    assert invited.accounts().devices(account_id(invited.accounts(), "alice")) == []
    assert browser.get("/whoami").status_code == 401


def test_signing_out_from_another_site_is_refused(invited: Server) -> None:
    browser = invited.website()
    sign_in(browser, invited)

    assert browser.post("/sign-out", headers={"Origin": "https://evil.example"}).status_code == 403
    assert len(invited.accounts().devices(account_id(invited.accounts(), "alice"))) == 1


def test_a_website_socket_through_a_real_engine_gets_a_subprotocol_it_offered_back(
    server: Server,
) -> None:
    """A browser drops a socket whose server echoes none of the subprotocols it offered, and the
    engine echoes only a key's, which the website's socket never carries."""
    auth.save_token("carol-token")
    server.register({"carol": "carol-old-shared-key"})
    accounts = server.accounts()
    accounts.set_profile_token("carol", "carol-token")
    _, key = accounts.add_device(account_id(accounts, "carol"), "website", "Chrome on a Mac")
    browser = server.website()
    cookie = {"Origin": WEBSITE, "Cookie": f"__Host-atlas={key}"}

    with (
        serve_on_socket(create_app(), paths.profile_socket("carol", server.sockets)),
        browser.websocket_connect("/ws", subprotocols=["atlas-client.1.2.0"], headers=cookie) as ws,
    ):
        accepted = ws.accepted_subprotocol

    assert accepted == "atlas-client.1.2.0"


def test_signing_out_closes_the_browsers_open_socket_at_once(invited: Server) -> None:
    browser = invited.website()
    sign_in(browser, invited)
    cookie = f"__Host-atlas={browser.cookies.get('__Host-atlas')}"

    with browser.websocket_connect("/echo", headers={"Origin": WEBSITE, "Cookie": cookie}) as ws:
        ws.send_text("hello")
        assert ws.receive_text() == "alice: hello"
        browser.post("/sign-out", headers={"Origin": WEBSITE})
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_text()

    assert closed.value.code == 1008


def test_a_dead_cookie_is_cleared_and_never_throttles_the_sign_in(invited: Server) -> None:
    browser = invited.website()
    browser.cookies.set("__Host-atlas", "expired-key", domain="atlas.esoteria.ai")

    answers = [browser.get("/health") for _ in range(15)]

    assert {a.status_code for a in answers} == {401}
    assert any(
        c.startswith("__Host-atlas=") and "max-age=0" in c.lower()
        for c in answers[0].headers.get_list("set-cookie")
    )
    assert browser.get("/sign-in").status_code == 200


def test_a_computer_still_using_a_dead_key_never_keeps_its_address_from_signing_in(
    invited: Server,
) -> None:
    # A desktop client retries a key its server stopped taking many times a minute.
    browser = invited.website()
    for _ in range(15):
        browser.get("/health", headers=bearer("stale-key"))

    assert browser.get("/health", headers=bearer("stale-key")).status_code == 429
    assert browser.get("/sign-in").status_code == 200
    assert browser.get("/sign-in/google", follow_redirects=False).status_code == 302
    assert browser.get("/download").status_code == 200


def test_a_browser_turned_away_for_too_many_wrong_keys_is_told_why(invited: Server) -> None:
    browser = invited.website()
    for _ in range(10):
        browser.get("/health", headers=bearer("stale-key"))

    page = browser.get("/connect/anything", headers={"Accept": "text/html"})

    assert page.status_code == 429
    assert "Too many tries" in page.text
    assert int(page.headers["Retry-After"]) > 0


@pytest.mark.parametrize(
    "failure",
    [
        "http_error",
        "connect_error",
        "bad_json",
        "missing_jwks_uri",
        "bad_jwks",
        "missing_token_endpoint",
    ],
)
def test_openid_identity_refuses_sign_in_when_discovery_or_jwks_fails(failure: str) -> None:
    jwks_url = "https://accounts.google.com/jwks"
    valid_jwk = RSAKey.generate_key(2048).as_dict(private=False)

    def respond(request: real_httpx.Request) -> real_httpx.Response:
        if str(request.url) == GOOGLE_DISCOVERY:
            if failure == "http_error":
                return real_httpx.Response(503, text="unavailable")
            if failure == "connect_error":
                raise real_httpx.ConnectError("connection refused", request=request)
            if failure == "bad_json":
                return real_httpx.Response(200, text="not-json")
            if failure == "missing_jwks_uri":
                return real_httpx.Response(200, json={"token_endpoint": "https://example/token"})
            if failure == "missing_token_endpoint":
                return real_httpx.Response(200, json={"jwks_uri": jwks_url})
            return real_httpx.Response(
                200,
                json={"jwks_uri": jwks_url, "token_endpoint": "https://example/token"},
            )
        if str(request.url) == jwks_url:
            if failure == "bad_jwks":
                return real_httpx.Response(200, json={"keys": [{"kty": "invalid"}]})
            return real_httpx.Response(200, json={"keys": [valid_jwk]})
        raise AssertionError(f"unexpected request {request.url}")

    provider = Provider("google", "client-id", "client-secret", GOOGLE_DISCOVERY)
    openid = OpenId(transport=real_httpx.MockTransport(respond))

    with pytest.raises(SignInRefused):
        asyncio.run(
            openid.identity(
                provider,
                code="auth-code",
                redirect_uri="https://atlas.example/sign-in/return",
                verifier="verifier",
                nonce="nonce",
            )
        )
