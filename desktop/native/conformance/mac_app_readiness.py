"""Replay partial fixture startup replies without launching an app or needing Accessibility."""

import copy
from unittest.mock import patch

from mac_app_driving import Element, Report, Session, fixture_state

UNTITLED: Element = {
    "ok": True,
    "window": {
        "x": 120,
        "y": 532,
        "width": 640,
        "height": 428,
        "subrole": "AXStandardWindow",
        "id": 27,
    },
    "scale": 1.8691588785,
    "snapshot": "e00f4ee2",
    "truncated": False,
}
READY = copy.deepcopy(UNTITLED)
READY["window"]["title"] = "Atlas conformance fixture"


class RecordedSession(Session):
    """The helper's replies, retaining the final state once startup stops changing."""

    def __init__(self, *replies: Element) -> None:
        self.replies = list(replies)

    def ask(self, request: Element) -> Element:
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


class ReplayClock:
    """Startup time advances only when the driver waits, never with host scheduling delays."""

    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def replay(*replies: Element, wait_seconds: float = 1.0) -> Element:
    """The fixture's startup state from recorded replies and a virtual readiness deadline."""
    clock = ReplayClock()
    with (
        patch("mac_app_driving.time.monotonic", clock.monotonic),
        patch("mac_app_driving.time.sleep", clock.sleep),
    ):
        return fixture_state(RecordedSession(*replies), 42, wait_seconds=wait_seconds)


def checks() -> int:
    report = Report()
    state = replay(UNTITLED, READY)
    report.check(
        "fixture readiness waits for its title after its AX window appears",
        state == READY,
        state,
    )
    report.check(
        "fixture readiness handles a window published before its title",
        replay({"ok": False, "error": "no_window"}, UNTITLED, READY) == READY,
    )
    denied = {"ok": False, "error": "accessibility_denied"}
    report.check(
        "fixture readiness preserves an Accessibility refusal",
        replay(denied) == denied,
    )
    report.check(
        "an untitled fixture still fails its title assertion at the deadline",
        replay(UNTITLED) == UNTITLED,
    )
    wrong = {**READY, "window": {**READY["window"], "title": "Another window"}}
    report.check(
        "fixture readiness never hides the wrong titled window",
        replay(wrong, READY) == wrong,
    )
    return report.failures


if __name__ == "__main__":
    raise SystemExit(1 if checks() else 0)
