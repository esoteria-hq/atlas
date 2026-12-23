"""The input watch must accept stop and reject invalid requests without starting a watch."""

from collections.abc import Callable
from typing import Any

Check = Callable[[dict[str, Any]], bool]

BAD_REQUEST = {"ok": False, "error": "bad_request"}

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
]
