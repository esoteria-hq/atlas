"""The Windows helper and an app that stops answering, live against the app fixture, as
../contract.md says.

The fixture's second window, on a thread of its own, stops answering on cue. Each request to it
answers by about 3.25 s, the app's next request is refused at once while another app still
answers, and the app answers again once its window does. A request answered late changes nothing
later requests act on, and an app-state cut short still gives a snapshot that works.
"""

from __future__ import annotations

import time
from contextlib import AbstractContextManager
from typing import Any, Protocol

from mac_app_driving import Report, find, middle
from windows_app_launch import eventually

# The time an app-* request's waits on the app share, as ../contract.md sets it.
REQUEST_SECONDS = 3
# Past the helper's 3.25 s, under the 5 s after which Windows draws a ghost window over a hung one.
STALL_SECONDS = 4.5
SHORT_STALL_SECONDS = 2.75
AUTOMATION_FAILED = {"ok": False, "error": "automation_failed"}
NOT_RESPONDING = {"ok": False, "error": "app_not_responding"}
MOVED = {"ok": True, "via": "events"}


class Asker(Protocol):
    def ask(self, request: dict[str, Any]) -> dict[str, Any]: ...


class Fixture(Protocol):
    def begin(self, label: str) -> None: ...

    def copy(self) -> AbstractContextManager[int]: ...


def stalled(
    session: Asker,
    app: Fixture,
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
    woken = eventually(lambda: session.ask(then), lambda reply: reply.get("ok") is True)
    return {
        "reply": reply,
        "seconds": round(seconds, 2),
        "next": {key: next_reply.get(key) for key in ("ok", "error")},
        "next_seconds": round(next_seconds, 2),
        "another_app": {key: other.get(key) for key in ("ok", "error")},
        "once_it_answers": {key: woken.get(key) for key in ("ok", "error")},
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


def stuck_window(
    session: Asker, report: Report, app: Fixture, pid: int, target: dict[str, Any]
) -> None:
    app.begin("stuck")
    windows = session.ask({"cmd": "app-state", "pid": pid}).get("windows", [])
    shown = [each for each in windows if each.get("title") == "Atlas stuck fixture"]
    if not report.check("the fixture's stuck window shows", len(shown) == 1, windows):
        return
    stuck = {"pid": pid, "window": shown[0]["id"]}
    with app.copy() as other:
        shot = stalled(
            session,
            app,
            {"cmd": "app-screenshot", **stuck},
            {"cmd": "app-state", **target},
            {"cmd": "app-state", "pid": other},
        )
    report.check(
        "app-screenshot of a window whose app stops answering answers automation_failed within "
        "4 s, the app's next request app_not_responding at once while another app still answers, "
        "and the app answers again once its window does",
        answered_in_time(shot),
        shot,
    )
    state = session.ask({"cmd": "app-state", **stuck})
    label = find(state, "Text", title="Stuck clicks 0")
    if not report.check(
        "app-state reads the stuck window while it answers", "id" in label, state.get("elements")
    ):
        return
    after = {"cmd": "app-screenshot", **target}
    read = stalled(session, app, {"cmd": "app-state", **stuck}, after)
    report.check(
        "app-state of a window whose app stops answering answers automation_failed within 4 s, "
        "and the app's next request app_not_responding at once until it answers again",
        answered_in_time(read),
        read,
    )
    aimed = {"snapshot": state["snapshot"], "element": label["id"]}
    moved = session.ask({"cmd": "app-move", **stuck, **aimed})
    report.check(
        "an app-state that returns after its request answered leaves the snapshot before it",
        moved == MOVED,
        moved,
    )
    click = stalled(session, app, {"cmd": "app-click", **stuck, **middle(label)}, after)
    report.check(
        "app-click on a window whose app stops answering answers automation_failed within 4 s, "
        "and the app's next request app_not_responding at once until it answers again",
        answered_in_time(click),
        click,
    )
    label_after = find(session.ask({"cmd": "app-state", **stuck}), "Text")
    report.check(
        "an app-click that returns after its request answered never clicks",
        label_after.get("title") == "Stuck clicks 0",
        label_after,
    )
    app.begin(f"stall {round(SHORT_STALL_SECONDS * 1000)}")
    began = time.monotonic()
    short = session.ask({"cmd": "app-state", **stuck})
    seconds = time.monotonic() - began
    used = session.ask(
        {"cmd": "app-move", **stuck, "snapshot": short.get("snapshot"), "element": 0}
    )
    report.check(
        "app-state of a window that answers again just before its 3 s run out answers in time, "
        "truncated, with a snapshot a later request uses",
        short.get("ok") is True
        and short.get("truncated") is True
        and seconds < REQUEST_SECONDS + 0.25
        and used == MOVED,
        {"seconds": round(seconds, 2), "reply": short, "move": used},
    )
