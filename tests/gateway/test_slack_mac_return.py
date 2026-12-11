import logging
from urllib.parse import urlencode

import pytest

from tests.gateway.servers import Server

EXPIRED = "This link expired or was already used. Start again from Atlas."


def _state(profile: str = "alice", port: str = "54321") -> str:
    return f"v1.{profile}.{'ab' * 32}.{port}"


def test_a_macs_slack_return_is_sent_on_to_its_engine_with_only_what_slack_returned(
    server: Server,
) -> None:
    returned = {
        "code": "1601185521.1601185521000.5fcd6a1e8b0e4c32",
        "state": _state(),
        "scope": "chat:write",
        "next": "https://elsewhere.example",
    }

    response = server.gateway().get("/slack/return", params=returned, follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "http://127.0.0.1:54321/?" + urlencode(
        {"code": returned["code"], "state": _state()}
    )
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_a_refused_slack_sign_in_reaches_the_macs_engine_with_its_error(server: Server) -> None:
    returned = {
        "error": "access_denied",
        "error_description": "The user said no & left",
        "state": _state(port="1024"),
    }

    response = server.gateway().get("/slack/return", params=returned, follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "http://127.0.0.1:1024/?" + urlencode(
        {
            "state": _state(port="1024"),
            "error": "access_denied",
            "error_description": "The user said no & left",
        }
    )


def test_a_return_naming_no_registered_profile_is_sent_on_all_the_same(server: Server) -> None:
    response = server.gateway().get(
        "/slack/return",
        params={"code": "c1", "state": _state("mallory", "65535")},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"].startswith("http://127.0.0.1:65535/?")


@pytest.mark.parametrize(
    "query",
    [
        {"code": "c1", "state": _state(port="80")},
        {"code": "c1", "state": _state(port="1023")},
        {"code": "c1", "state": _state(port="70000")},
        {"code": "c1", "state": _state(port="065535")},
        {"code": "c1", "state": _state(port="5000a")},
        {"code": "c1", "state": f"v1.alice.{'ab' * 32}"},
        {"code": "c1", "state": f"v1.alice.{'ab' * 32}.extra.5000"},
        {"code": "c1", "state": f"v1.alice.{'ab' * 32}.5000.6000"},
        {"code": "c1", "state": "v1.alice.short.5000"},
        {"code": "c1", "state": f"v1.alice.{'ab' * 32}.5000@evil.example"},
        {"code": "c1"},
        {},
    ],
)
def test_a_return_with_a_bad_state_gets_the_expired_link_page_and_goes_nowhere(
    server: Server, query: dict[str, str]
) -> None:
    gateway = server.gateway()

    response = gateway.get("/slack/return", params=query, follow_redirects=False)

    assert response.status_code == 400
    assert "location" not in response.headers
    assert response.text == gateway.get("/oauth/callback").text
    assert EXPIRED in response.text


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_only_a_get_is_sent_on(server: Server, method: str) -> None:
    response = server.gateway().request(
        method,
        "/slack/return",
        params={"code": "c1", "state": _state()},
        follow_redirects=False,
    )

    assert response.status_code == 400
    assert "location" not in response.headers
    assert EXPIRED in response.text


def test_bad_returns_count_toward_the_throttle(server: Server) -> None:
    gateway = server.gateway()

    for _ in range(10):
        gateway.get("/slack/return", params={"state": _state(port="80")})
    blocked = gateway.get(
        "/slack/return", params={"code": "c", "state": _state()}, follow_redirects=False
    )

    assert blocked.status_code == 429


def test_the_code_and_state_are_never_logged(
    server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="atlas.gateway")
    gateway = server.gateway()

    gateway.get(
        "/slack/return",
        params={"code": "secret-code-1", "state": _state()},
        follow_redirects=False,
    )
    gateway.get("/slack/return", params={"code": "secret-code-2", "state": _state(port="80")})

    assert "/slack/return 303" in caplog.text
    assert "/slack/return 400" in caplog.text
    assert "secret-code" not in caplog.text
    assert "ab" * 32 not in caplog.text
    assert "54321" not in caplog.text


def test_the_sign_in_return_still_reaches_the_profile_its_state_names(server: Server) -> None:
    state = f"v1.alice.{'ab' * 32}"

    response = server.gateway().get("/oauth/callback", params={"code": "c1", "state": state})

    assert response.json() == {"profile": "alice", "query": f"code=c1&state={state}"}
