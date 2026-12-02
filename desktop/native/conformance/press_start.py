"""What a press asks the helper as its key goes down, checked over two asks each (run by run.py):
`clock` moves forward, and `frontmost`'s window_bounds are the window `capture` pictures, where
the capsule opens."""

from collections.abc import Callable
from typing import Any

Replies = Callable[[list[str]], list[dict[str, Any]]]


def checks(replies: Replies) -> int:
    return clock_moves(replies) + front_window_is_captures(replies)


def clock_moves(replies: Replies) -> int:
    """`clock` moves forward between two asks, in nanoseconds."""
    first, second = (replies(['{"cmd": "clock"}', '{"cmd": "clock"}']) + [{}, {}])[:2]
    passed = (
        isinstance(first.get("now_ns"), int)
        and isinstance(second.get("now_ns"), int)
        and 0 < second["now_ns"] - first["now_ns"] < 5_000_000_000
    )
    print(f"{'PASS' if passed else 'FAIL'}  clock moves forward: {first} then {second}")
    return int(not passed)


def front_window_is_captures(replies: Replies) -> int:
    """The same bounds whenever capture has a picture of the same app, from the first thing a
    fresh helper is asked, as the first press after Atlas starts asks it. Without a picture (no
    grant, no window) only their shape is checked, by run.py's frontmost case."""
    front, captured = (replies(['{"cmd": "frontmost"}', '{"cmd": "capture"}']) + [{}, {}])[:2]
    name = "a fresh helper's first frontmost has window_bounds equal to capture's bounds"
    if "bounds" not in captured or front.get("pid") != captured.get("pid"):
        why = captured.get("no_image") or captured.get("error") or "another app came to the front"
        print(f"SKIP  {name}: no picture of the same app here ({why})")
        return 0
    seen = front.get("window_bounds")
    passed = seen == captured["bounds"]
    print(f"{'PASS' if passed else 'FAIL'}  {name}: {seen} and {captured['bounds']}")
    return int(not passed)
