"""`activate`: only its refusals are asked, as a real one would take the front from whoever runs
the conformance. Windows hasn't built it, so it answers `unknown_command`."""

from collections.abc import Callable
from typing import Any

Check = Callable[[dict[str, Any]], bool]

BAD_REQUEST = {"ok": False, "error": "bad_request"}

CASES: list[tuple[str, str, Check, tuple[str, ...]]] = [
    (
        "activate needs a pid",
        '{"cmd": "activate"}',
        lambda r: r == BAD_REQUEST,
        ("macos",),
    ),
    (
        "activate's pid is a number",
        '{"cmd": "activate", "pid": "1"}',
        lambda r: r == BAD_REQUEST,
        ("macos",),
    ),
    (
        "activate names an app that isn't running",
        '{"cmd": "activate", "pid": 2147483646}',
        lambda r: r == {"ok": False, "error": "app_not_running"},
        ("macos",),
    ),
    (
        "activate is not built on Windows",
        '{"cmd": "activate", "pid": 1}',
        lambda r: r == {"ok": False, "error": "unknown_command"},
        ("windows",),
    ),
]
