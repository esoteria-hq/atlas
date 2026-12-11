"""The gateway's line about the keys it refuses: one per address a minute, naming the key by
its hash's prefix and the app by what it says of itself, so whose app keeps sending a dead key
can be found."""

import hashlib
import logging
import time

import pytest
from starlette.testclient import WebSocketDenialResponse

from atlas.api.contracts import compatibility
from atlas.bearer import BEARER_SUBPROTOCOL
from atlas.gateway import browser, refusals
from atlas.gateway.refusals import CLIENT_VERSION_SUBPROTOCOL
from tests.gateway.servers import Server, bearer

# An old Atlas's desktop: its own polls, the key its server stopped taking, and its app's words.
OLD_ATLAS = {
    "X-Forwarded-For": "203.0.113.9",
    "User-Agent": "Mozilla/5.0 Atlas/0.4.2 Chrome/128.0 Electron/32.1.2 Safari/537.36",
}
DEAD_KEY = "d" * 64
PREFIX = hashlib.sha256(DEAD_KEY.encode()).hexdigest()[:8]


def _refused(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("refused ")]


def test_a_refused_key_is_logged_by_its_prefix_and_app_never_the_key(
    server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="atlas.gateway")
    gateway = server.gateway()

    gateway.get(
        "/stream/items",
        headers={**OLD_ATLAS, **bearer(DEAD_KEY), "X-Atlas-Client-Version": "0.1.8"},
    )

    [line] = _refused(caplog)
    assert f"key {PREFIX}" in line
    assert "401 GET /stream/items" in line
    assert "version 0.1.8" in line
    assert "Atlas/0.4.2" in line and "Electron/32.1.2" in line
    assert DEAD_KEY not in caplog.text


def test_one_line_a_minute_per_address_counts_the_refusals_it_left_out(
    server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="atlas.gateway")
    gateway = server.gateway()
    old_atlas = {**OLD_ATLAS, **bearer(DEAD_KEY)}

    statuses = [gateway.get("/settings", headers=old_atlas).status_code for _ in range(30)]
    elsewhere = gateway.get("/whoami", headers={"X-Forwarded-For": "198.51.100.4"} | bearer("x"))
    server.now[0] += 61
    gateway.get("/device/actions", headers=old_atlas)

    assert statuses == [401] * 10 + [429] * 20
    assert elsewhere.status_code == 401
    first, other_address, a_minute_on = _refused(caplog)
    assert "401 GET /settings" in first and f"key {PREFIX}" in first
    assert "key 2d711642" in other_address  # sha256("x")
    assert "401 GET /device/actions" in a_minute_on
    assert "more since 29" in a_minute_on


def test_a_throttled_request_is_logged_with_the_key_it_brought(
    server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="atlas.gateway")
    gateway = server.gateway()
    # Sign-in returns naming no profile throttle the address, and are no key's refusal.
    for _ in range(10):
        gateway.get(
            "/oauth/callback", params={"state": f"v1.mallory.{'ab' * 32}"}, headers=OLD_ATLAS
        )

    throttled = gateway.get("/discovery/status", headers={**OLD_ATLAS, **bearer(DEAD_KEY)})

    assert throttled.status_code == 429
    [line] = _refused(caplog)
    assert "429 GET /discovery/status" in line and f"key {PREFIX}" in line
    assert DEAD_KEY not in caplog.text


def test_a_request_with_no_key_is_logged_as_bringing_none(
    server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="atlas.gateway")

    server.gateway().get("/stream/changes", headers=OLD_ATLAS)

    [line] = _refused(caplog)
    assert "key none" in line and "401 GET /stream/changes" in line


def test_a_dead_website_key_is_logged_by_its_prefix_never_the_key(
    server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="atlas.gateway")

    server.gateway().get(
        "/whoami", headers={**OLD_ATLAS, "Cookie": f"{browser.KEY_COOKIE}={DEAD_KEY}"}
    )

    [line] = _refused(caplog)
    assert f"key {PREFIX}" in line
    assert DEAD_KEY not in caplog.text


def test_what_an_app_says_of_itself_is_cut_short_and_kept_to_one_printable_line(
    server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="atlas.gateway")

    server.gateway().get(
        "/whoami",
        headers={
            "X-Forwarded-For": "203.0.113.9",
            "User-Agent": "evil\x7f\tline " + "x" * 300,
            "X-Atlas-Client-Version": "1.0.0 refused key ffffffff",
        },
    )

    [line] = _refused(caplog)
    assert "\t" not in line and "\x7f" not in line
    assert "x" * 200 not in line and "x" * 180 in line
    assert "version 1.0.0?refused?key?ffffffff" in line


def test_a_refused_socket_is_logged_with_the_version_its_subprotocol_carries(
    server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="atlas.gateway")

    with (
        pytest.raises(WebSocketDenialResponse),
        server.gateway().websocket_connect(
            "/ws",
            subprotocols=[BEARER_SUBPROTOCOL + DEAD_KEY, CLIENT_VERSION_SUBPROTOCOL + "0.1.8"],
            headers={"X-Forwarded-For": "203.0.113.9"},
        ),
    ):
        pass

    [line] = _refused(caplog)
    assert f"key {PREFIX}" in line and "version 0.1.8" in line
    assert DEAD_KEY not in caplog.text


def test_the_gateway_reads_the_version_by_the_wires_own_names() -> None:
    assert refusals.CLIENT_VERSION_HEADER.decode() == compatibility.CLIENT_VERSION_HEADER
    assert refusals.CLIENT_VERSION_SUBPROTOCOL == compatibility.CLIENT_VERSION_SUBPROTOCOL


def test_a_path_holding_line_breaks_is_logged_on_one_line(
    server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="atlas.gateway")
    forged = "/discovery/status%0Arefused%20401%20GET%20/forged%0D%0A" + "a" * 400

    server.gateway().get(forged, headers={**OLD_ATLAS, **bearer(DEAD_KEY)})

    [line] = _refused(caplog)
    assert "\n" not in line and "\r" not in line
    assert line.count("refused ") == 1
    assert line.startswith("refused 401 GET /discovery/status?refused?401?GET?/forged??aaa")
    assert f" key {PREFIX} " in line
    assert "a" * 201 not in line


def _scope(agent: bytes = b"curl/8.5.0") -> dict[str, object]:
    return {"method": "GET", "headers": [(b"user-agent", agent)]}


def test_past_its_table_of_addresses_a_new_address_gets_no_line_until_a_minute_passes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(refusals, "SWEEP_AT", 3)
    now = [1000.0]
    lines = refusals.RefusalLines(lambda: now[0])

    first = [lines.line(f"203.0.113.{n}", _scope(), "/x", 401, None) for n in range(3)]
    flood = [lines.line(f"198.51.100.{n}", _scope(), "/x", 401, None) for n in range(50)]
    known = lines.line("203.0.113.0", _scope(), "/x", 401, None)
    now[0] += 61
    a_minute_on = lines.line("203.0.113.0", _scope(), "/x", 401, None)
    new_again = lines.line("198.51.100.7", _scope(), "/x", 401, None)

    assert all(first)
    assert flood == [None] * 50
    assert known is None
    assert a_minute_on is not None and "more since 1" in a_minute_on
    assert new_again is not None and "more since 0" in new_again


def test_a_flood_of_new_addresses_costs_each_refusal_no_more_than_the_first() -> None:
    # Rebuilding the table on every refusal past its size would make a flood of new addresses slow.
    lines = refusals.RefusalLines(lambda: 1000.0)
    started = time.monotonic()

    for n in range(30_000):
        lines.line(f"2001:db8::{n:x}", _scope(), "/x", 401, None)

    assert time.monotonic() - started < 5
