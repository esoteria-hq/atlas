"""Self-hosted Web UI served directly by `atlas serve`: /sign-in, /app, /web/*, HttpOnly cookie
auth with same-origin enforcement, and cookie-only sign-out."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketDenialResponse

from atlas import connect_command
from atlas.api import auth
from atlas.api.app import create_app
from tests.api.rpc import Rpc


def _fake_dist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    dist = tmp_path / "web_dist"
    assets = dist / "assets"
    web_dir = dist / "web"
    assets.mkdir(parents=True)
    web_dir.mkdir(parents=True)
    (web_dir / "index.html").write_text(
        "<!doctype html><html><head><title>Atlas</title></head>"
        "<body><div id='root'></div></body></html>",
        encoding="utf-8",
    )
    (assets / "app.js").write_text("console.log('atlas');", encoding="utf-8")
    monkeypatch.setenv("ATLAS_WEB_DIST", str(dist))
    return dist


def test_unauthenticated_app_redirects_to_sign_in_and_web_assets_require_auth(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_dist(tmp_path, monkeypatch)
    auth.save_token("secret-token-1")
    client = TestClient(create_app())

    redirect = client.get("/app", follow_redirects=False)
    assert redirect.status_code == 302
    assert redirect.headers["location"] == "/sign-in?next=%2Fapp"

    assert client.get("/web/assets/app.js").status_code == 401


def test_sign_in_accepts_token_and_connect_code_and_sets_httponly_cookie(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_dist(tmp_path, monkeypatch)
    auth.save_token("secret-token-2")
    client = TestClient(create_app())

    page = client.get("/sign-in")
    assert page.status_code == 200
    assert "Sign in" in page.text

    bad = client.post("/sign-in", data={"token": "wrong-token"}, follow_redirects=False)
    assert bad.status_code == 401

    connect_code = connect_command.code("http://100.64.0.9:8700", "secret-token-2")
    ok = client.post(
        "/sign-in",
        data={"token": connect_code, "next": "/app"},
        follow_redirects=False,
    )
    assert ok.status_code == 303
    assert ok.headers["location"] == "/app"
    set_cookie = ok.headers.get("set-cookie", "").lower()
    assert "atlas_token=" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=strict" in set_cookie

    app_page = client.get("/app")
    assert app_page.status_code == 200
    assert '<meta name="atlas-self-hosted" content="1">' in app_page.text
    assert "microphone=(self)" in app_page.headers.get("permissions-policy", "")

    asset = client.get("/web/assets/app.js")
    assert asset.status_code == 200
    assert "atlas" in asset.text

    # Path traversal outside web dist is refused.
    assert client.get("/web/../index.html").status_code in (400, 404)
    assert client.get("/web/%2e%2e/secret.txt").status_code in (400, 404)


def test_cookie_auth_enforces_same_origin_on_ws_and_mutations_and_sign_out_keeps_profile_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_dist(tmp_path, monkeypatch)
    auth.save_token("secret-token-3")
    client = TestClient(create_app())

    ok = client.post("/sign-in", data={"token": "secret-token-3"}, follow_redirects=False)
    assert ok.status_code == 303

    # Health works via same-origin cookie.
    assert client.get("/health").status_code == 200

    # Cross-origin WebSocket with cookie is refused; missing Origin is also refused.
    with (
        pytest.raises(WebSocketDenialResponse) as cross,
        client.websocket_connect("/ws", headers={"Origin": "https://evil.example"}),
    ):
        pass
    assert cross.value.status_code == 401

    with pytest.raises(WebSocketDenialResponse) as no_origin, client.websocket_connect("/ws"):
        pass
    assert no_origin.value.status_code == 401

    # Same-origin WebSocket with cookie and browser client-version subprotocol echoes the
    # subprotocol per RFC 6455 so real browsers complete the handshake instead of closing 1006.
    with client.websocket_connect(
        "/ws",
        headers={"Origin": "http://testserver"},
        subprotocols=["atlas-client.0.1.14"],
    ) as ws:
        assert ws.accepted_subprotocol == "atlas-client.0.1.14"
        rpc = Rpc(ws)
        assert rpc.call("ping") == {}

    # Cross-origin POST sign-out is refused.
    cross_out = client.post("/account/sign-out", headers={"Origin": "https://evil.example"})
    assert cross_out.status_code == 401

    # Same-origin cookie sign-out clears the browser cookie WITHOUT revoking token.sha256.
    signed_out = client.post("/account/sign-out", headers={"Origin": "http://testserver"})
    assert signed_out.status_code == 200
    assert signed_out.json() == {"signed_out": 1}

    # Browser cookie is gone, so unauthenticated health now fails with 401...
    assert client.get("/health").status_code == 401
    # ...while the profile's Bearer token (desktop/CLI) still works!
    assert (
        client.get("/health", headers={"Authorization": "Bearer secret-token-3"}).status_code == 200
    )


def test_sign_in_rejects_open_redirect_next_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_dist(tmp_path, monkeypatch)
    auth.save_token("secret-token-4")
    client = TestClient(create_app())

    for unsafe in (
        "https://evil.example/steal",
        "//evil.example/steal",
        "/\\evil.example/steal",
        "/\t/evil.example/steal",
        "/\r\n/evil.example/steal",
    ):
        response = client.post(
            "/sign-in",
            data={"token": "secret-token-4", "next": unsafe},
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert response.headers["location"] == "/app"

    # Already-authenticated GET /sign-in also sanitizes `next` and allows valid local paths.
    unsafe_get = client.get("/sign-in", params={"next": "/\t/evil.example"}, follow_redirects=False)
    assert unsafe_get.status_code == 302
    assert unsafe_get.headers["location"] == "/app"

    safe_get = client.get("/sign-in", params={"next": "/shared/abc?v=1"}, follow_redirects=False)
    assert safe_get.status_code == 302
    assert safe_get.headers["location"] == "/shared/abc?v=1"


def test_root_redirects_to_app_when_web_ui_built_and_no_oauth_params(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_dist(tmp_path, monkeypatch)
    auth.save_token("secret-token-5")
    client = TestClient(create_app())

    root = client.get("/", follow_redirects=False)
    assert root.status_code == 302
    assert root.headers["location"] == "/app"

    # An OAuth return on `/` still runs the callback handler instead of redirecting.
    oauth_return = client.get("/", params={"state": "expired"}, follow_redirects=False)
    assert oauth_return.status_code == 400
    assert "expired" in oauth_return.text


def test_self_hosted_web_security_headers_and_sign_in_throttle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_dist(tmp_path, monkeypatch)
    auth.save_token("secret-token-6")
    client = TestClient(create_app())

    sign_in_page = client.get("/sign-in")
    assert sign_in_page.status_code == 200
    sign_in_csp = sign_in_page.headers.get("content-security-policy", "")
    assert "unsafe-inline" not in sign_in_csp
    assert "'sha256-" in sign_in_csp
    assert sign_in_page.headers.get("referrer-policy") == "no-referrer"
    assert sign_in_page.headers.get("x-content-type-options") == "nosniff"

    ok = client.post("/sign-in", data={"token": "secret-token-6"}, follow_redirects=False)
    assert ok.status_code == 303

    app_page = client.get("/app")
    assert app_page.status_code == 200
    app_csp = app_page.headers.get("content-security-policy", "")
    assert "default-src 'self'" in app_csp
    assert "frame-ancestors 'none'" in app_csp
    assert app_page.headers.get("referrer-policy") == "same-origin"

    # Repeated failed sign-in attempts from one client are throttled with 429.
    fresh = TestClient(create_app())
    statuses = [
        fresh.post("/sign-in", data={"token": "wrong"}, follow_redirects=False).status_code
        for _ in range(11)
    ]
    assert statuses[:10] == [401] * 10
    assert statuses[10] == 429
