import hashlib
import json
import logging
import time
from typing import Any
from urllib.parse import urlencode

import pytest
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect

from atlas import paths
from atlas.api import auth
from atlas.api.app import create_app
from tests.fakes.fake_profile import NEVER_MADE
from tests.fakes.fake_stt import ScriptedSpeechToText
from tests.fakes.unix_server import serve_on_socket
from tests.gateway.servers import Server, bearer, eventually


def test_a_token_reaches_its_own_profile_and_no_other(server: Server) -> None:
    gateway = server.gateway()

    alice = gateway.get("/whoami", headers=bearer("alice-token")).json()
    bob = gateway.get("/whoami", headers=bearer("bob-token")).json()

    assert alice == {"profile": "alice", "authorization": "Bearer alice-token"}
    assert bob == {"profile": "bob", "authorization": "Bearer bob-token"}


@pytest.mark.parametrize("headers", [{}, bearer("guessed-token"), {"Authorization": "Basic x"}])
def test_a_request_without_a_known_token_is_refused(
    server: Server, headers: dict[str, str]
) -> None:
    response = server.gateway().get("/whoami", headers=headers)

    assert response.status_code == 401


def test_a_request_body_reaches_the_profile_and_its_answer_comes_back(server: Server) -> None:
    body = bytes(range(256)) * 64

    response = server.gateway().post("/echo", content=body, headers=bearer("bob-token"))

    assert response.content == body


def test_the_health_check_answers_without_a_token(server: Server) -> None:
    response = server.gateway().get("/gateway/health")

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_a_socket_token_reaches_its_own_profile_with_the_subprotocol_echoed(
    server: Server,
) -> None:
    gateway = server.gateway()

    with gateway.websocket_connect("/echo", subprotocols=["atlas-bearer.bob-token"]) as socket:
        socket.send_text("hello")
        text = socket.receive_text()
        socket.send_bytes(b"\x00\x01\xff")
        audio = socket.receive_bytes()
        accepted = socket.accepted_subprotocol

    assert text == "bob: hello"
    assert audio == b"\x00\x01\xff"
    assert accepted == "atlas-bearer.bob-token"


def test_a_socket_carries_the_address_caddy_saw_so_a_sign_in_returns_there(
    server: Server,
) -> None:
    with server.gateway().websocket_connect(
        "/echo",
        subprotocols=["atlas-bearer.bob-token"],
        headers={"x-forwarded-host": "atlas.esoteria.ai", "x-forwarded-proto": "https"},
    ) as socket:
        socket.send_text("address")
        address = socket.receive_text()

    assert address == "https://atlas.esoteria.ai"


def test_a_socket_without_a_known_token_is_refused(server: Server) -> None:
    with (
        pytest.raises(WebSocketDenialResponse) as refused,
        server.gateway().websocket_connect("/echo", subprotocols=["atlas-bearer.guess"]),
    ):
        pass

    assert refused.value.status_code == 401


def test_a_close_from_the_profile_reaches_the_rep_with_its_code(server: Server) -> None:
    with server.gateway().websocket_connect(
        "/echo", subprotocols=["atlas-bearer.alice-token"]
    ) as socket:
        socket.send_text("close:4001")
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_text()

    assert closed.value.code == 4001


def test_a_close_from_the_rep_reaches_the_profile_with_its_code(server: Server) -> None:
    with server.gateway().websocket_connect(
        "/echo", subprotocols=["atlas-bearer.alice-token"]
    ) as socket:
        socket.send_text("ping")
        socket.receive_text()
        socket.close(code=4002)

    assert eventually(lambda: server.profiles["alice"].close_codes == [4002])


def test_a_dictate_take_runs_through_the_gateway_to_a_real_profile(server: Server) -> None:
    stt = ScriptedSpeechToText(text="Hi Sarah, see you Tuesday.")
    auth.save_token("carol-token")
    server.register({"alice": "alice-token", "carol": "carol-token"})

    with (
        serve_on_socket(
            create_app(speech_to_text=stt), paths.profile_socket("carol", server.sockets)
        ),
        server.gateway().websocket_connect(
            "/voice/dictate", subprotocols=["atlas-bearer.carol-token"]
        ) as socket,
    ):
        socket.send_json({"type": "start", "take_id": "take-1", "app": "Mail"})
        socket.send_bytes(b"\x01\x00\x02\x00")
        socket.send_json({"type": "stop"})
        final = socket.receive_json()

    assert stt.streams[0].audio == [b"\x01\x00\x02\x00"]
    assert final == {
        "type": "transcript.final",
        "take_id": "take-1",
        "text": "Hi Sarah, see you Tuesday.",
    }


def test_a_profile_that_isnt_listening_fails_only_its_own_requests(server: Server) -> None:
    server.register({"alice": "alice-token", "carol": "carol-token"})
    gateway = server.gateway()

    carol = gateway.get("/whoami", headers=bearer("carol-token"))
    alice = gateway.get("/whoami", headers=bearer("alice-token"))

    assert carol.status_code == 502
    assert alice.json()["profile"] == "alice"


def test_wrong_tokens_from_one_address_are_throttled(server: Server) -> None:
    gateway = server.gateway()
    guesser = {"X-Forwarded-For": "10.0.0.1, 203.0.113.9"}

    misses = [
        gateway.get("/whoami", headers={**guesser, **bearer(f"guess-{n}")}).status_code
        for n in range(10)
    ]
    throttled = gateway.get("/whoami", headers={**guesser, **bearer("guess-10")})
    elsewhere = gateway.get(
        "/whoami", headers={"X-Forwarded-For": "198.51.100.4"} | bearer("bob-token")
    )

    assert misses == [401] * 10
    assert throttled.status_code == 429
    assert int(throttled.headers["Retry-After"]) > 0
    assert elsewhere.json()["profile"] == "bob"


def test_a_working_key_is_never_throttled_by_an_old_atlas_on_its_address(server: Server) -> None:
    # An old Atlas on the same network keeps presenting a key the server stopped taking (seen on
    # the server 2026-11-03 to 11-08); the signed-in Atlas beside it still gets through.
    gateway = server.gateway()
    office = {"X-Forwarded-For": "203.0.113.9"}
    for n in range(10):
        gateway.get("/whoami", headers={**office, **bearer(f"old-atlas-{n}")})

    signed_in = gateway.get("/whoami", headers={**office, **bearer("alice-token")})
    still_wrong = gateway.get("/whoami", headers={**office, **bearer("old-atlas-0")})

    assert signed_in.json()["profile"] == "alice"
    assert still_wrong.status_code == 429


def test_the_throttle_lifts_once_the_window_has_passed(server: Server) -> None:
    gateway = server.gateway()
    for n in range(10):
        gateway.get("/whoami", headers=bearer(f"guess-{n}"))

    server.now[0] += 61

    assert gateway.get("/whoami", headers=bearer("alice-token")).status_code == 200


def test_requests_with_no_token_never_count_toward_the_throttle(server: Server) -> None:
    gateway = server.gateway()

    for _ in range(20):
        gateway.get("/whoami")

    assert gateway.get("/whoami", headers=bearer("alice-token")).status_code == 200


def test_a_new_profile_is_reachable_without_a_restart(server: Server) -> None:
    gateway = server.gateway()
    assert gateway.get("/whoami", headers=bearer("bob-token-2")).status_code == 401

    server.register({"alice": "alice-token", "bob": "bob-token-2"})

    assert gateway.get("/whoami", headers=bearer("bob-token-2")).json()["profile"] == "bob"
    assert gateway.get("/whoami", headers=bearer("bob-token")).status_code == 401


def test_an_unreadable_registry_keeps_the_last_good_one(server: Server) -> None:
    gateway = server.gateway()
    gateway.get("/whoami", headers=bearer("alice-token"))

    server.registry.write_text('{"profiles": {"alice": ')

    assert gateway.get("/whoami", headers=bearer("alice-token")).json()["profile"] == "alice"


@pytest.mark.parametrize("name", ["../alice", "Alice", "a" * 27, "alice/serve.sock", ""])
def test_a_registry_entry_with_an_invalid_name_is_ignored(server: Server, name: str) -> None:
    server.register({name: "sneaky-token", "bob": "bob-token"})

    response = server.gateway().get("/whoami", headers=bearer("sneaky-token"))

    assert response.status_code == 401


def test_the_log_names_the_profile_and_never_the_token(
    server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="atlas.gateway")
    gateway = server.gateway()

    gateway.get("/whoami?q=1", headers=bearer("alice-token"))
    gateway.get("/whoami", headers=bearer("guessed-token"))
    with gateway.websocket_connect("/echo", subprotocols=["atlas-bearer.bob-token"]) as socket:
        socket.send_text("hi")
        socket.receive_text()

    assert "alice" in caplog.text and "/whoami" in caplog.text and "200" in caplog.text
    assert "401" in caplog.text
    for token in ("alice-token", "guessed-token", "bob-token"):
        assert token not in caplog.text


def _state(profile: str) -> str:
    return f"v1.{profile}.{'ab' * 32}"


def test_a_sign_in_return_reaches_the_profile_its_state_names_without_a_token(
    server: Server,
) -> None:
    gateway = server.gateway()

    alice = gateway.get("/oauth/callback", params={"code": "c1", "state": _state("alice")})
    bob = gateway.get("/oauth/callback", params={"code": "c2", "state": _state("bob")})

    assert alice.json() == {"profile": "alice", "query": f"code=c1&state={_state('alice')}"}
    assert bob.json()["profile"] == "bob"


@pytest.mark.parametrize(
    "query",
    [
        {"code": "c1", "state": _state("mallory")},
        {"code": "c1", "state": "v1.alice.short"},
        {"code": "c1", "state": f"v1.alice.{'ab' * 32}.extra"},
        {"code": "c1", "state": "../alice"},
        {"code": "c1"},
        {},
    ],
)
def test_a_sign_in_return_naming_no_profile_gets_the_same_page_as_an_expired_link(
    server: Server, query: dict[str, str]
) -> None:
    response = server.gateway().get("/oauth/callback", params=query)

    assert response.status_code == 400
    assert "This link expired or was already used. Start again from Atlas." in response.text
    assert response.text == server.gateway().get("/oauth/callback").text


def test_a_no_that_names_no_sign_in_says_nothing_was_connected(server: Server) -> None:
    # OpenRouter sends no state back when the user says no.
    response = server.gateway().get("/oauth/callback", params={"error": "access_denied"})

    assert response.status_code == 200
    assert "You said no, so nothing was connected." in response.text


def test_only_the_sign_in_return_goes_without_a_token(server: Server) -> None:
    gateway = server.gateway()

    put = gateway.put("/oauth/callback", params={"state": _state("alice")})
    other = gateway.get("/oauth/other", params={"state": _state("alice")})

    assert (put.status_code, other.status_code) == (401, 401)


def test_a_sign_in_return_posted_back_is_sent_on_as_the_get_every_other_one_is(
    server: Server,
) -> None:
    gateway = server.gateway()
    form = {"code": "c1", "state": _state("alice"), "scope": "developer/v1/all"}

    posted = gateway.post("/oauth/callback", data=form, follow_redirects=False)
    followed = gateway.post("/oauth/callback", data=form)

    # Copper posts its return; the gateway sends the browser on with the code and state alone.
    assert posted.status_code == 303
    assert posted.headers["location"] == f"/oauth/callback?code=c1&state={_state('alice')}"
    assert followed.json() == {"profile": "alice", "query": f"code=c1&state={_state('alice')}"}


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        (urlencode({"code": "c1", "state": _state("alice"), "pad": "x" * 9000}), None),
        (json.dumps({"code": "c1", "state": _state("alice")}), "application/json"),
    ],
    ids=["too_long", "not_a_form"],
)
def test_a_posted_return_too_long_or_not_a_form_gets_the_expired_link_page(
    server: Server, content: str, kind: str | None
) -> None:
    headers = {"Content-Type": kind or "application/x-www-form-urlencoded"}

    response = server.gateway().post(
        "/oauth/callback", content=content, headers=headers, follow_redirects=False
    )

    assert response.status_code == 400
    assert "This link expired or was already used. Start again from Atlas." in response.text


def test_sign_in_returns_naming_no_profile_count_toward_the_throttle(server: Server) -> None:
    gateway = server.gateway()

    for _ in range(10):
        gateway.get("/oauth/callback", params={"state": _state("mallory")})
    blocked = gateway.get("/oauth/callback", params={"code": "c", "state": _state("alice")})

    assert blocked.status_code == 429


def test_the_sign_in_returns_code_is_never_logged(
    server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="atlas.gateway")
    gateway = server.gateway()

    gateway.get("/oauth/callback", params={"code": "secret-code-1", "state": _state("alice")})
    gateway.get("/oauth/callback", params={"code": "secret-code-2", "state": _state("mallory")})

    assert "/oauth/callback" in caplog.text
    assert "secret-code" not in caplog.text


@pytest.mark.parametrize(
    "returned",
    [
        {"code": "1601185521.1601185521000.5fcd6a1e8b0e4c32", "state": _state("alice")},
        {"error": "access_denied", "state": _state("alice")},
    ],
)
def test_a_slack_sign_in_return_reaches_its_profile_with_the_code_kept_out_of_the_log(
    server: Server, caplog: pytest.LogCaptureFixture, returned: dict[str, str]
) -> None:
    caplog.set_level(logging.DEBUG, logger="atlas.gateway")

    response = server.gateway().get("/oauth/callback", params=returned)

    assert response.json() == {"profile": "alice", "query": urlencode(returned)}
    assert "/oauth/callback" in caplog.text
    assert "1601185521" not in caplog.text


def test_an_admins_approval_is_thanked_by_the_gateway_whatever_profile_it_names(
    server: Server,
) -> None:
    gateway = server.gateway()

    known = gateway.get(
        "/oauth/callback", params={"admin_consent": "True", "state": _state("alice")}
    )
    unknown = gateway.get(
        "/oauth/callback", params={"admin_consent": "True", "state": _state("mallory")}
    )

    assert (known.status_code, unknown.status_code) == (200, 200)
    assert known.text == unknown.text
    assert "Atlas is approved for your company" in known.text


def test_returns_a_profile_refuses_count_toward_the_throttle(server: Server) -> None:
    gateway = server.gateway()

    for _ in range(10):
        gateway.get("/oauth/callback", params={"code": "forged", "state": _state("alice")})
    blocked = gateway.get("/oauth/callback", params={"code": "c", "state": _state("alice")})

    assert blocked.status_code == 429


def _admin_link(profile: str, random: str = "ab" * 32) -> str:
    return f"/connect/{profile}.{random}"


def test_an_admin_link_reaches_the_profile_it_names_without_a_token(server: Server) -> None:
    gateway = server.gateway()

    alice = gateway.get(_admin_link("alice"), follow_redirects=False)
    bob = gateway.get(_admin_link("bob"), follow_redirects=False)

    assert alice.json() == {"profile": "alice", "path": _admin_link("alice")}
    assert bob.json()["profile"] == "bob"


@pytest.mark.parametrize(
    "path",
    [
        _admin_link("mallory"),
        "/connect/alice.short",
        f"/connect/alice.{'ab' * 32}.extra",
        "/connect/alice",
        "/connect/",
        _admin_link("Alice"),
    ],
)
def test_an_admin_link_naming_no_profile_gets_the_same_page_as_an_expired_link(
    server: Server, path: str
) -> None:
    response = server.gateway().get(path)

    assert response.status_code == 400
    assert response.text == server.gateway().get("/oauth/callback").text


def test_only_a_get_of_an_admin_link_goes_without_a_token(server: Server) -> None:
    response = server.gateway().post(_admin_link("alice"))

    assert response.status_code == 401


def test_admin_links_naming_no_profile_count_toward_the_throttle(server: Server) -> None:
    gateway = server.gateway()

    for _ in range(10):
        gateway.get(_admin_link("mallory"))
    blocked = gateway.get(_admin_link("alice"))

    assert blocked.status_code == 429


def test_admin_links_a_profile_refuses_count_toward_the_throttle(server: Server) -> None:
    gateway = server.gateway()

    for _ in range(10):
        gateway.get(_admin_link("alice", NEVER_MADE))
    blocked = gateway.get(_admin_link("alice"))

    assert blocked.status_code == 429


def test_an_admin_link_is_never_logged(server: Server, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="atlas.gateway")
    gateway = server.gateway()

    gateway.get(_admin_link("alice", "cd" * 32))
    gateway.get(_admin_link("mallory", "ef" * 32))

    assert "/connect/" in caplog.text
    assert ("cd" * 32 not in caplog.text, "ef" * 32 not in caplog.text) == (True, True)


# What Caddy adds to every request it passes the gateway: the host and scheme the caller used.
CADDY = {"x-forwarded-host": "atlas.esoteria.ai", "x-forwarded-proto": "https"}


def test_the_gateway_serves_atlass_client_description_naming_the_sign_in_return_without_a_token(
    server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="atlas.gateway")

    response = server.gateway().get("/oauth/client.json", headers=CADDY)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {
        "client_id": "https://atlas.esoteria.ai/oauth/client.json",
        "client_name": "Atlas",
        "redirect_uris": ["https://atlas.esoteria.ai/oauth/callback"],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }
    assert "/oauth/client.json 200" in caplog.text


def test_the_client_description_is_on_whichever_host_caddy_serves(server: Server) -> None:
    caddy = {"x-forwarded-host": "staging.esoteria.ai", "x-forwarded-proto": "https"}

    described = server.gateway().get("/oauth/client.json", headers=caddy).json()

    assert described["client_id"] == "https://staging.esoteria.ai/oauth/client.json"
    assert described["redirect_uris"] == ["https://staging.esoteria.ai/oauth/callback"]


def test_only_a_get_of_the_client_description_goes_without_a_token(server: Server) -> None:
    gateway = server.gateway()

    post = gateway.post("/oauth/client.json", headers=CADDY)
    unforwarded = gateway.get("/oauth/client.json")

    assert post.status_code == 401
    # Caddy names the host on every request; without it there is no address to describe.
    assert unforwarded.status_code == 404


def test_linear_event_routes_only_to_registered_profile_and_bounds_body(server: Server) -> None:
    route = "a" * 32
    document = json.loads(server.registry.read_text())
    document["linear_events"] = {route: {"profile": "alice", "connection_id": "connection-one"}}
    server.registry.write_text(json.dumps(document))
    gateway = server.gateway()
    response = gateway.post("/events/linear/" + route, content=b"signed-body")
    assert response.json() == {
        "profile": "alice",
        "body": "signed-body",
        "connection": "connection-one",
    }
    assert gateway.post("/events/linear/" + "b" * 32, content=b"guess").status_code == 404
    assert (
        gateway.post("/events/linear/" + route, content=b"x" * (256 * 1024 + 1)).status_code == 413
    )
    assert gateway.put("/events/linear/" + route).status_code == 401
    document["profiles"].pop("alice")
    server.registry.write_text(json.dumps(document))
    assert gateway.post("/events/linear/" + route).status_code == 404


def test_app_wide_slack_callback_fans_only_to_covered_profiles_after_signature_verification(
    server: Server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hmac

    secret = "gateway-slack-test-signing-012345"
    monkeypatch.setenv("ATLAS_SLACK_SIGNING_SECRET", secret)
    route = "c" * 32
    document = json.loads(server.registry.read_text())
    document["slack_events"] = {
        route: [
            {
                "profile": "alice",
                "connection_id": "slack-alice",
                "workspace_id": "T1",
                "channel_ids": ["C0DEAL"],
            },
            {
                "profile": "bob",
                "connection_id": "slack-bob",
                "workspace_id": "T1",
                "channel_ids": ["C0DEAL"],
            },
        ]
    }
    server.registry.write_text(json.dumps(document))
    body = json.dumps(
        {
            "type": "event_callback",
            "team_id": "T1",
            "event_id": "Ev1",
            "event": {"type": "message", "channel": "C0DEAL"},
        }
    ).encode()
    stamp = str(int(time.time()))
    signature = (
        "v0="
        + hmac.new(
            secret.encode(), b"v0:" + stamp.encode() + b":" + body, hashlib.sha256
        ).hexdigest()
    )
    gateway = server.gateway()
    assert gateway.post("/events/slack/" + route, content=body).status_code == 401
    for name in ("alice", "bob"):
        assert (
            gateway.get("/event-receipts", headers=bearer(name + "-token")).json()["deliveries"]
            == []
        )
    result = gateway.post(
        "/events/slack/" + route,
        content=body,
        headers={
            "x-slack-request-timestamp": stamp,
            "x-slack-signature": signature,
            "x-atlas-slack-connection": "forged",
        },
    )
    assert result.status_code == 202 and result.json()["accepted"]
    for name in ("alice", "bob"):
        deliveries = gateway.get("/event-receipts", headers=bearer(name + "-token")).json()[
            "deliveries"
        ]
        assert deliveries == [{"body": body.decode(), "connection": "slack-" + name}]
    document["profiles"].pop("bob")
    server.registry.write_text(json.dumps(document))
    assert (
        gateway.post(
            "/events/slack/" + route,
            content=body,
            headers={
                "x-slack-request-timestamp": stamp,
                "x-slack-signature": signature,
            },
        ).status_code
        == 202
    )
    assert (
        len(gateway.get("/event-receipts", headers=bearer("alice-token")).json()["deliveries"]) == 2
    )


def signed_slack(
    secret: str, payload: dict[str, Any] | None = None
) -> tuple[bytes, dict[str, str]]:
    import hmac

    body = json.dumps(
        payload
        or {
            "type": "event_callback",
            "team_id": "T1",
            "event_id": "Ev1",
            "event": {"type": "message", "channel": "C0DEAL"},
        }
    ).encode()
    stamp = str(int(time.time()))
    signed = hmac.new(secret.encode(), b"v0:" + stamp.encode() + b":" + body, hashlib.sha256)
    return body, {
        "x-slack-request-timestamp": stamp,
        "x-slack-signature": "v0=" + signed.hexdigest(),
    }


SLACK_SECRET = "gateway-slack-test-signing-012345"


def two_slack_users(server: Server, route: str) -> None:
    document = json.loads(server.registry.read_text())
    document["slack_events"] = {
        route: [
            {"profile": name, "connection_id": "slack-" + name, "workspace_id": "T1",
             "user_id": user, "channel_ids": ["C0DEAL"]}
            for name, user in (("alice", "U1"), ("bob", "U2"))
        ]
    }  # fmt: skip
    server.registry.write_text(json.dumps(document))


@pytest.mark.parametrize(
    ("event", "reached"),
    [
        # A first DM: the conversation is on nobody's list yet; Slack names whom it is for.
        ({"team_id": "T1", "channel": "D0NEW", "authorized": "U1"}, {"alice"}),
        # A Slack Connect channel names the customer's workspace; the user's own is authorized.
        ({"team_id": "TCUSTOMER", "channel": "C0DEAL", "authorized": "U2"}, {"alice", "bob"}),
        ({"team_id": "T1", "channel": "D0THEIRS", "authorized": "U9"}, set[str]()),
    ],
)
def test_slacks_authorizations_route_events_the_channel_lists_dont_hold_yet(
    server: Server, monkeypatch: pytest.MonkeyPatch, event: dict[str, str], reached: set[str]
) -> None:
    monkeypatch.setenv("ATLAS_SLACK_SIGNING_SECRET", SLACK_SECRET)
    route = "c" * 32
    two_slack_users(server, route)
    body, headers = signed_slack(
        SLACK_SECRET,
        {
            "type": "event_callback",
            "team_id": event["team_id"],
            "event_id": "Ev1",
            "authorizations": [{"team_id": "T1", "user_id": event["authorized"]}],
            "event": {"type": "message", "channel": event["channel"]},
        },
    )
    result = server.gateway().post("/events/slack/" + route, content=body, headers=headers)
    assert result.status_code == 202
    assert {name for name in ("alice", "bob") if server.profiles[name].deliveries} == reached


def test_slack_can_verify_the_events_url_before_anyone_has_connected(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_SLACK_SIGNING_SECRET", SLACK_SECRET)
    challenge = {"type": "url_verification", "challenge": "slack-challenge", "token": "x"}
    body, headers = signed_slack(SLACK_SECRET, challenge)
    gateway = server.gateway()
    answer = gateway.post("/events/slack/" + "c" * 32, content=body, headers=headers)
    assert answer.status_code == 200 and answer.json() == {"challenge": "slack-challenge"}
    unsigned = gateway.post("/events/slack/" + "c" * 32, content=body)
    assert unsigned.status_code == 404


@pytest.mark.parametrize(("bob", "status"), [("slack-gone", 202), ("slack-busy", 503)])
def test_only_a_profile_that_may_succeed_later_makes_slack_retry_everyone(
    server: Server,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    bob: str,
    status: int,
) -> None:
    secret = "gateway-slack-test-signing-012345"
    monkeypatch.setenv("ATLAS_SLACK_SIGNING_SECRET", secret)
    route = "c" * 32
    document = json.loads(server.registry.read_text())
    document["slack_events"] = {
        route: [
            {"profile": name, "connection_id": connection, "workspace_id": "T1",
             "channel_ids": ["C0DEAL"]}
            for name, connection in (("alice", "slack-alice"), ("bob", bob))
        ]
    }  # fmt: skip
    server.registry.write_text(json.dumps(document))
    body, headers = signed_slack(secret)
    with caplog.at_level(logging.INFO, logger="atlas.gateway"):
        result = server.gateway().post("/events/slack/" + route, content=body, headers=headers)
    assert result.status_code == status
    assert len(server.profiles["bob"].deliveries) == 1
    assert secret not in caplog.text and headers["x-slack-signature"] not in caplog.text


@pytest.mark.parametrize("provider", ["google", "graph", "custom"])
def test_fixed_source_routes_preserve_provider_verification_and_bound_body(
    server: Server,
    provider: str,
) -> None:
    route = "d" * 32
    document = json.loads(server.registry.read_text())
    document["source_events"] = {provider: {route: {"profile": "alice"}}}
    server.registry.write_text(json.dumps(document))
    gateway = server.gateway()
    result = gateway.post(
        "/events/" + provider + "/" + route + "?validationToken=proof",
        content=b"source-body",
        headers={"authorization": "Bearer provider-jwt", "x-goog-channel-token": "private-proof"},
    )
    assert result.json() == {
        "profile": "alice",
        "provider": provider,
        "body": "source-body",
        "query": "validationToken=proof",
        "authorization": "Bearer provider-jwt",
        "channel": "private-proof",
        "route": route,
    }
    assert gateway.post("/events/" + provider + "/" + "e" * 32).status_code == 404
    assert (
        gateway.post(
            "/events/" + provider + "/" + route, content=b"x" * (256 * 1024 + 1)
        ).status_code
        == 413
    )
    assert gateway.get("/events/" + provider + "/" + route).status_code == 401
    document["profiles"].pop("alice")
    server.registry.write_text(json.dumps(document))
    assert gateway.post("/events/" + provider + "/" + route).status_code == 404
