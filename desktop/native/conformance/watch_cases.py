"""The input watch accepts stop, rejects invalid requests, and survives rapid start/stop toggles."""

from collections.abc import Callable
from typing import Any

Check = Callable[[dict[str, Any]], bool]

BAD_REQUEST = {"ok": False, "error": "bad_request"}
TAP_REFUSED = {"ok": False, "error": "tap_refused"}


def _started_or_refused(reply: dict[str, Any]) -> bool:
    return reply == {"ok": True} or reply == TAP_REFUSED


CASES: list[tuple[str, str, Check, tuple[str, ...]]] = [
    (
        "stopping the input watch needs no system grant",
        '{"cmd": "watch-screen-input", "on": false}',
        lambda r: r.get("ok") is True,
        ("macos", "windows"),
    ),
    (
        "the input watch refuses a non-boolean switch",
        '{"cmd": "watch-screen-input", "on": "no"}',
        lambda r: r == BAD_REQUEST,
        ("macos", "windows"),
    ),
    (
        "the input watch starts cleanly or reports tap_refused",
        '{"cmd": "watch-screen-input", "on": true}',
        _started_or_refused,
        ("windows",),
    ),
    (
        "the input watch stops cleanly immediately after start",
        '{"cmd": "watch-screen-input", "on": false}',
        lambda r: r == {"ok": True},
        ("windows",),
    ),
    (
        "the input watch restarts cleanly right after stop",
        '{"cmd": "watch-screen-input", "on": true}',
        _started_or_refused,
        ("windows",),
    ),
    (
        "the input watch stops cleanly after rapid restart",
        '{"cmd": "watch-screen-input", "on": false}',
        lambda r: r == {"ok": True},
        ("windows",),
    ),
]
