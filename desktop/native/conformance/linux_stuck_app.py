"""Linux helper stuck-app timeout checks, live against linux-app-fixture.cpp.

The fixture's secondary window stalls on cue: each request answers `automation_failed` around
3.25 s, follow-up requests to the same process answer `app_not_responding` immediately while
another process continues answering, snapshots prior to a stalled `app-state` stay intact,
stalled clicks never land after timeout, and a 2.75 s stall answers `truncated: true` in time.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any, Protocol

from mac_app_driving import Report, find, middle

REQUEST_SECONDS = 3
STALL_SECONDS = 4.5
SHORT_STALL_SECONDS = 2.75
AUTOMATION_FAILED = {"ok": False, "error": "automation_failed"}
NOT_RESPONDING = {"ok": False, "error": "app_not_responding"}
EVENTS = {"ok": True, "via": "events"}


class Asker(Protocol):
    def ask(self, request: dict[str, Any]) -> dict[str, Any]: ...


class FixtureHandle(Protocol):
    def begin(self, label: str) -> None: ...

    def copy(self) -> AbstractContextManager[int]: ...


def eventually[T](read: Callable[[], T], ready: Callable[[T], bool], seconds: float = 2.5) -> T:
    deadline = time.monotonic() + seconds
    value = read()
    while not ready(value) and time.monotonic() < deadline:
        time.sleep(0.05)
        value = read()
    return value


def stalled(
    session: Asker,
    app: FixtureHandle,
    request: dict[str, Any],
    then: dict[str, Any],
    elsewhere: dict[str, Any] | None = None,
) -> dict[str, Any]:
    app.begin(f"stall {round(STALL_SECONDS * 1000)}")
    began = time.monotonic()
    reply = session.ask(request)
    seconds = time.monotonic() - began
    next_began = time.monotonic()
    next_reply = session.ask(then)
    next_seconds = time.monotonic() - next_began
    other = session.ask(elsewhere) if elsewhere else {"ok": True}
    time.sleep(max(0.0, began + STALL_SECONDS - time.monotonic()))
    woken = eventually(lambda: session.ask(then), lambda r: r.get("ok") is True, seconds=3.0)
    return {
        "reply": reply,
        "seconds": round(seconds, 2),
        "next": {k: next_reply.get(k) for k in ("ok", "error")},
        "next_seconds": round(next_seconds, 2),
        "another_app": {k: other.get(k) for k in ("ok", "error")},
        "once_it_answers": {k: woken.get(k) for k in ("ok", "error")},
    }


def answered_in_time(result: dict[str, Any]) -> bool:
    return (
        result["reply"] == AUTOMATION_FAILED
        and REQUEST_SECONDS - 0.5 <= result["seconds"] < REQUEST_SECONDS + 1
        and result["next"] == NOT_RESPONDING
        and result["next_seconds"] < 1
        and result["another_app"]["ok"] is True
        and result["once_it_answers"]["ok"] is True
    )


def stuck_window_checks(
    session: Asker, report: Report, app: FixtureHandle, pid: int, target: dict[str, Any]
) -> None:
    app.begin("stuck")
    windows = eventually(
        lambda: session.ask({"cmd": "app-state", "pid": pid}).get("windows", []),
        lambda ws: any(w.get("title") == "Atlas stuck fixture" for w in ws),
    )
    shown = [w for w in windows if w.get("title") == "Atlas stuck fixture"]
    if not report.check("the fixture's stuck window appears", len(shown) == 1, windows):
        return
    stuck = {"pid": pid, "window": shown[0]["id"]}

    with app.copy() as other_pid:
        shot = stalled(
            session,
            app,
            {"cmd": "app-screenshot", **stuck},
            {"cmd": "app-state", **target},
            {"cmd": "app-state", "pid": other_pid},
        )
    report.check(
        "stuck app-screenshot answers automation_failed (~3.25s), next answers "
        "app_not_responding immediately while another app still answers, and recovers",
        answered_in_time(shot),
        shot,
    )

    state = session.ask({"cmd": "app-state", **stuck})
    btn = find(state, "push button", title="Stuck clicks 0")
    if not report.check("app-state reads stuck window while responsive", "id" in btn, state):
        return

    read = stalled(session, app, {"cmd": "app-state", **stuck}, {"cmd": "app-screenshot", **target})
    moved = session.ask(
        {"cmd": "app-move", **stuck, "snapshot": state["snapshot"], "element": btn["id"]}
    )
    report.check(
        "stuck app-state answers automation_failed -> app_not_responding "
        "and preserves prior snapshot",
        answered_in_time(read) and moved == EVENTS,
        {"read": read, "move": moved},
    )

    clicked = stalled(
        session,
        app,
        {"cmd": "app-click", **stuck, **middle(btn)},
        {"cmd": "app-screenshot", **target},
    )
    btn_after = find(session.ask({"cmd": "app-state", **stuck}), "push button")
    report.check(
        "stuck app-click answers automation_failed -> app_not_responding "
        "and never clicks after timeout",
        answered_in_time(clicked) and btn_after.get("title") == "Stuck clicks 0",
        {"click": clicked, "after": btn_after},
    )

    app.begin(f"stall {round(SHORT_STALL_SECONDS * 1000)}")
    began = time.monotonic()
    short = session.ask({"cmd": "app-state", **stuck})
    seconds = time.monotonic() - began
    used = session.ask(
        {"cmd": "app-move", **stuck, "snapshot": short.get("snapshot"), "element": 0}
    )
    report.check(
        "short-stalled app-state answers in time, truncated, with usable snapshot",
        short.get("ok") is True
        and short.get("truncated") is True
        and seconds < REQUEST_SECONDS + 0.35
        and used == EVENTS,
        {"seconds": round(seconds, 2), "ok": short.get("ok"), "truncated": short.get("truncated")},
    )
