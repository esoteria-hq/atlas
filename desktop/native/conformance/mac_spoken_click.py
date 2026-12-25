"""A spoken control's click (`front_only`), which works only in the front window (../contract.md).

mac-app-fixture.swift comes to the front here, which would take it from whoever runs this by hand,
so only CI runs it. `mac_app_driving.py` checks what a spoken click refuses behind other windows.
"""

from __future__ import annotations

import os
import sys
import time
from typing import Any

from mac_app_driving import REPLY_SECONDS, Report, Session, find, fixture


def checks(binary: str) -> int:
    """The number of checks that failed."""
    report = Report()
    session = Session(binary)
    try:
        if session.ask({"cmd": "permissions"}).get("accessibility") is True:
            spoken_clicks(session, report)
        else:
            report.skip("a spoken click in the front window", "Accessibility is not granted")
    finally:
        session.close()
    return report.failures


def spoken_clicks(session: Session, report: Report) -> None:
    if not os.environ.get("CI"):
        report.skip("a spoken click in the front window", "it takes the front, so only CI runs it")
        return
    with fixture(front=True) as pid:
        deadline = time.monotonic() + REPLY_SECONDS
        while (now := session.ask({"cmd": "frontmost"})).get("pid") != pid:
            if time.monotonic() >= deadline:
                break
            time.sleep(0.1)
        if not report.check("the fixture came to the front", now.get("pid") == pid, now):
            return
        look = {"cmd": "app-state", "pid": pid, "front_only": True}
        state = session.ask(look)
        window = state.get("window", {}).get("id")

        def click(seen: dict[str, Any], role: str, title: str) -> dict[str, Any]:
            aim = {
                "snapshot": seen.get("snapshot"),
                "element": find(seen, role, title=title).get("id"),
            }
            return session.ask(
                {"cmd": "app-click", "pid": pid, "window": window, "front_only": True, **aim}
            )

        if not report.check(
            "app-state reads the front window for a spoken request", state.get("ok") is True, state
        ):
            return
        disabled = click(state, "AXButton", "Disabled")
        report.check(
            "a spoken click refuses a disabled control in the front window",
            disabled == {"ok": False, "error": "element_not_found"},
            disabled,
        )
        pressed = click(state, "AXCheckBox", "Flag")
        again = click(state, "AXCheckBox", "Flag")
        report.check(
            "a spoken click presses a checkbox once, and never again on the same look",
            pressed == {"ok": True, "via": "ax_press"}
            and again == {"ok": False, "error": "snapshot_expired"},
            [pressed, again],
        )
        after = session.ask(look)
        report.check(
            "the checkbox changed once and nothing else was pressed",
            find(after, "AXCheckBox", title="Flag").get("value") == 1
            and find(after, "AXStaticText", value="Pressed 0") != {},
            after.get("elements"),
        )


if __name__ == "__main__":
    sys.exit(1 if checks(sys.argv[1]) else 0)
