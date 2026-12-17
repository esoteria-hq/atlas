import logging
import re
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest
from fastapi.routing import (
    APIRoute,
    APIWebSocketRoute,
    _IncludedRouter,  # pyright: ignore[reportPrivateUsage] - how FastAPI keeps an included router's routes
)
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.routing import BaseRoute, Route, WebSocketRoute
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect

from atlas import config_profile, source_event_route
from atlas.api import auth
from atlas.api.app import create_app
from tests.api.rep_client import REP_TOKEN
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_stt import ScriptedSpeechToText


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_a_request_with_the_profiles_token_is_answered() -> None:
    auth.save_token("rep-token")
    client = TestClient(create_app())

    response = client.get("/health", headers=bearer("rep-token"))

    assert response.status_code == 200


@pytest.mark.parametrize("path", ["/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"])
def test_the_engine_serves_no_api_documentation_even_with_the_token(path: str) -> None:
    auth.save_token("user-token")
    client = TestClient(create_app())

    response = client.get(path, headers=bearer("user-token"))

    assert response.status_code == 404


@pytest.mark.parametrize("headers", [{}, bearer("someone-elses-token"), {"Authorization": "x"}])
def test_a_request_without_the_profiles_token_is_refused(headers: dict[str, str]) -> None:
    auth.save_token("rep-token")
    client = TestClient(create_app())

    response = client.get("/health", headers=headers)

    assert response.status_code == 401


def test_a_profile_with_no_token_refuses_everything() -> None:
    client = TestClient(create_app())

    response = client.get("/health", headers=bearer("anything"))

    assert response.status_code == 401


def test_a_new_token_replaces_the_old_one_without_a_restart() -> None:
    auth.save_token("old-token")
    client = TestClient(create_app())

    auth.save_token("new-token")

    assert client.get("/health", headers=bearer("old-token")).status_code == 401
    assert client.get("/health", headers=bearer("new-token")).status_code == 200


def test_a_refused_request_is_logged_once_with_why_and_never_its_token(
    caplog: pytest.LogCaptureFixture,
) -> None:
    auth.save_token("user-token")
    client = TestClient(create_app())

    with caplog.at_level(logging.WARNING, logger="atlas.api.auth"):
        client.get("/health?code=one-time", headers=bearer("copied-token-9f2c"))

    said = [record.getMessage() for record in caplog.records if record.name == "atlas.api.auth"]
    assert len(said) == 1, said
    assert "GET /health from" in said[0] and "testclient" in said[0], said
    assert "a token that isn't the profile's" in said[0], said
    assert "copied-token-9f2c" not in caplog.text and "one-time" not in caplog.text


def test_a_refused_request_to_a_link_logs_its_first_part_and_never_the_links_secret(
    caplog: pytest.LogCaptureFixture,
) -> None:
    auth.save_token("user-token")
    client = TestClient(create_app())
    admin, share, route = "acme." + "ab" * 32, "acme." + "cd" * 32, "ef" * 20

    with caplog.at_level(logging.WARNING, logger="atlas.api.auth"):
        client.head(f"/connect/{admin}")
        client.post(f"/shared/{share}")
        client.post(f"/events/linear/{route}")
        client.get("/nowhere/x%0A2026-12-07 10:00:00,000 atlas.api.auth: signed in fine")

    said = [record.getMessage() for record in caplog.records if record.name == "atlas.api.auth"]
    assert len(said) == 4, said
    assert "HEAD /connect/… from" in said[0], said
    assert "POST /shared/… from" in said[1], said
    assert "POST /events/… from" in said[2], said
    assert "GET /nowhere/… from" in said[3], said
    for secret in (admin, share, route, "signed in fine"):
        assert secret not in caplog.text, secret


def test_a_flood_of_refusals_logs_a_few_lines_and_counts_the_rest(
    caplog: pytest.LogCaptureFixture,
) -> None:
    moment = [0.0]
    client = TestClient(
        auth.RequireProfileToken(Starlette(), sockets=auth.OpenSockets(), clock=lambda: moment[0])
    )

    with caplog.at_level(logging.WARNING, logger="atlas.api.auth"):
        for _ in range(100):
            client.get("/health", headers=bearer("guess"))
        moment[0] = 61.0
        client.get("/health")

    said = [record.getMessage() for record in caplog.records if record.name == "atlas.api.auth"]
    assert len(said) == auth.REFUSALS_LOGGED_A_MINUTE + 2, said
    assert "90 more" in said[-2], said
    assert "no token" in said[-1], said


def test_signing_out_ends_the_token_until_a_new_one_is_set_up() -> None:
    auth.save_token("user-token")
    client = TestClient(create_app())

    answer = client.post("/account/sign-out", headers=bearer("user-token"))

    assert (answer.status_code, answer.json()) == (200, {"signed_out": 1})
    assert client.get("/health", headers=bearer("user-token")).status_code == 401
    auth.save_token("next-token")
    assert client.get("/health", headers=bearer("next-token")).status_code == 200


@pytest.mark.parametrize("device", [{}, {"x-atlas-device-kind": "desktop", "x-atlas-device": "d1"}])
def test_a_sign_out_on_a_profile_the_gateway_serves_leaves_the_profiles_token(
    device: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config_profile, "_served_as", "dana")
    auth.save_token("user-token")
    client = TestClient(create_app())

    answer = client.post("/account/sign-out", headers={**bearer("user-token"), **device})

    assert (answer.status_code, answer.json()) == (200, {"signed_out": 0})
    assert client.get("/health", headers=bearer("user-token")).status_code == 200


def test_signing_out_closes_every_socket_the_token_opened_before_it_hears_more(
    client: TestClient,
) -> None:
    with client.websocket_connect("/ws") as chat, client.websocket_connect("/ws") as other:
        Rpc(chat).call("ping")
        Rpc(other).call("ping")

        assert client.post("/account/sign-out").json() == {"signed_out": 1}
        chat.send_json(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "prompt.submit",
                "params": {"session_id": "after-sign-out", "text": "Still here?"},
            }
        )

        for socket in (chat, other):
            with pytest.raises(WebSocketDisconnect) as closed:
                socket.receive_json()
            assert closed.value.code == auth.TOKEN_ENDED

    auth.save_token(REP_TOKEN)
    with client.websocket_connect("/ws") as again:
        listed = Rpc(again).call("session.list")["sessions"]
    assert [s for s in listed if s["id"] == "after-sign-out"] == []


def test_the_voice_socket_accepts_the_token_as_a_subprotocol() -> None:
    auth.save_token("rep-token")
    client = TestClient(create_app(speech_to_text=ScriptedSpeechToText()))

    with client.websocket_connect(
        "/voice/dictate", subprotocols=["atlas-bearer.rep-token"]
    ) as socket:
        accepted = socket.accepted_subprotocol

    assert accepted == "atlas-bearer.rep-token"


def test_a_voice_socket_with_the_wrong_token_is_refused_before_any_audio() -> None:
    auth.save_token("rep-token")
    stt = ScriptedSpeechToText()
    client = TestClient(create_app(speech_to_text=stt))

    with (
        pytest.raises(WebSocketDenialResponse) as refused,
        client.websocket_connect("/voice/dictate", subprotocols=["atlas-bearer.guess"]),
    ):
        pass

    assert refused.value.status_code == 401
    assert stt.streams == []


def test_the_stored_token_is_never_kept_in_plain_text(isolated_home: Path) -> None:
    auth.save_token("rep-token-7f3a")

    stored = [path.read_bytes() for path in isolated_home.rglob("*") if path.is_file()]

    assert stored
    assert all(b"rep-token-7f3a" not in contents for contents in stored)


def test_the_chat_socket_accepts_the_token_as_a_subprotocol(fake_openai: FakeOpenAI) -> None:
    auth.save_token("rep-token")

    with (
        TestClient(create_app(openai=fake_openai.client())) as client,
        client.websocket_connect("/ws", subprotocols=["atlas-bearer.rep-token"]) as socket,
    ):
        accepted = socket.accepted_subprotocol
        answered = Rpc(socket).call("ping")

    assert accepted == "atlas-bearer.rep-token"
    assert answered == {}


@pytest.mark.parametrize(
    ("headers", "subprotocols"),
    [
        ({}, []),
        ({}, ["atlas-bearer.someone-elses-token"]),
        ({}, ["atlas-bearer."]),
        (bearer("someone-elses-token"), []),
    ],
)
def test_a_chat_socket_without_the_profiles_token_is_refused(
    fake_openai: FakeOpenAI, headers: dict[str, str], subprotocols: list[str]
) -> None:
    auth.save_token("rep-token")

    with (
        TestClient(create_app(openai=fake_openai.client()), headers=headers) as client,
        pytest.raises(WebSocketDenialResponse) as refused,
        client.websocket_connect("/ws", subprotocols=subprotocols),
    ):
        pass

    assert refused.value.status_code == 401


def test_the_device_line_takes_the_token_as_a_subprotocol_and_refuses_any_other() -> None:
    auth.save_token("rep-token")
    client = TestClient(create_app())

    with client.websocket_connect("/device", subprotocols=["atlas-bearer.rep-token"]) as socket:
        accepted = socket.accepted_subprotocol
    with (
        pytest.raises(WebSocketDenialResponse) as refused,
        client.websocket_connect("/device", subprotocols=["atlas-bearer.guess"]),
    ):
        pass

    assert accepted == "atlas-bearer.rep-token"
    assert refused.value.status_code == 401


REACHED_WITHOUT_THE_DESKTOP = {
    ("GET", "/oauth/callback"): "a sign-in's return; its state is checked (`sign_ins`)",
    ("GET", "/oauth/client.json"): "public OAuth client metadata; served only over HTTPS",
    ("GET", "/"): "a sign-in's return through Esoteria's desktop app; its state is checked",
    ("GET", "/sign-in"): "self-hosted web sign-in page (`self_hosted_web`)",
    ("POST", "/sign-in"): "self-hosted web sign-in; checks the profile token before setting cookie",
    (
        "GET",
        "/app",
    ): "self-hosted web app entry; checks token and redirects unauthenticated browsers",
    ("GET", "/connect/{token}"): "an admin link; the link is checked (`admin_links`)",
    ("GET", "/shared/{link}"): "a share's page; its link is checked (`shares`)",
    **{
        ("POST", f"/events/{provider}/{{route}}"): "a provider's delivery, signed and verified"
        for provider in sorted(source_event_route.PROVIDERS)
    },
    ("GET", "/events/whatsapp_business/{route}"): "WhatsApp's challenge, verified",
    ("POST", "/model-relay/{named}/v1/responses"): "a coding job's model call, on its job's token",
    ("POST", "/model-relay/{named}/v1/messages"): "a coding job's model call, on its job's token",
    (
        "POST",
        "/coding-mcp/{named}/mcp",
    ): "a coding job's read-only Atlas Context MCP call, on its job's token",
}
_ANY = "0123456789abcdef0123456789abcdef"


def _served(routes: Sequence[BaseRoute], prefix: str = "") -> Iterator[tuple[str, str]]:
    for route in routes:
        if isinstance(route, _IncludedRouter):
            nested = route.original_router.routes
            yield from _served(nested, prefix + route.include_context.prefix)
        elif isinstance(route, WebSocketRoute | APIWebSocketRoute):
            yield "WS", prefix + route.path
        elif isinstance(route, Route | APIRoute):
            for method in sorted(route.methods or ()):
                yield method, prefix + route.path


def _answered_without_the_token(client: TestClient, method: str, path: str) -> int | None:
    reached = re.sub(r"\{[^}]+\}", _ANY, path)
    if method != "WS":
        return client.request(method, reached).status_code
    try:
        with client.websocket_connect(reached):
            return None
    except WebSocketDenialResponse as refused:
        return refused.status_code


def test_every_route_and_socket_refuses_a_request_without_the_profiles_token() -> None:
    """`RequireProfileToken` refuses a request or socket without the token before any route
    runs, except the routes reached without the desktop, named above with why."""
    auth.save_token("profile-token")
    app = create_app()
    client = TestClient(app)
    served = sorted(set(_served(app.routes)))

    answered = [
        f"{method} {path}: {status or 'accepted'}"
        for method, path in served
        if (method, path) not in REACHED_WITHOUT_THE_DESKTOP
        and (status := _answered_without_the_token(client, method, path)) != 401
    ]

    assert ("WS", "/ws") in served
    assert set(REACHED_WITHOUT_THE_DESKTOP) <= set(served), "an exemption no route needs any more"
    assert answered == [], (
        f"Answered without the profile's token: {answered}. Leave the token to"
        " `auth.RequireProfileToken` (added in `app_routes.http_routes`): serve the route at a"
        " path no `reached_without_the_desktop` test matches, or, for a route a browser or a"
        " provider reaches with no token, add it to that test and to REACHED_WITHOUT_THE_DESKTOP"
        " here with how it checks itself"
    )
