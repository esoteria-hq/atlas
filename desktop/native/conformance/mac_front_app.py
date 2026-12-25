"""What works only in the app in front: a spoken control's click (`front_only`), and dictation's
`capture-writing`, `write-text` and `undo-writing` (../contract.md).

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
            in_front(session, report)
        else:
            report.skip("the app in front", "Accessibility is not granted")
    finally:
        session.close()
    return report.failures


def in_front(session: Session, report: Report) -> None:
    if not os.environ.get("CI"):
        report.skip("the app in front", "it takes the front, so only CI runs it")
        return
    with fixture(front=True) as pid:
        deadline = time.monotonic() + REPLY_SECONDS
        while (now := session.ask({"cmd": "frontmost"})).get("pid") != pid:
            if time.monotonic() >= deadline:
                break
            time.sleep(0.1)
        if not report.check("the fixture came to the front", now.get("pid") == pid, now):
            return
        writing(session, report, pid)
        spoken_clicks(session, report, pid)


# What Atlas always sends: a helper told of no blocked app or site refuses to write at all.
BLOCKED = {"apps": ["1Password"], "hosts": ["bank.example"]}
WORDS = "Meet Thursday \U0001f44b\U0001f3fd\nשלום"


def writing(session: Session, report: Report, pid: int) -> None:
    """Dictation into a real text view: written, undone, and refused once the field changed."""

    def ask(cmd: str, **fields: Any) -> dict[str, Any]:
        return session.ask({"cmd": cmd, "blocked": BLOCKED, **fields})

    def area() -> dict[str, Any]:
        state = session.ask({"cmd": "app-state", "pid": pid})
        return {**find(state, "AXTextArea"), "snapshot": state.get("snapshot")}

    def put(text: str) -> dict[str, Any]:
        """The text view holds `text` alone, focused, with the caret at its end."""
        seen = area()
        aim = {"pid": pid, "snapshot": seen["snapshot"], "element": seen.get("id")}
        session.ask({"cmd": "app-set-value", **aim, "value": text})
        seen = area()
        aim = {"pid": pid, "snapshot": seen["snapshot"], "element": seen.get("id")}
        focused = session.ask({"cmd": "app-click", **aim})
        session.ask({"cmd": "app-key", "pid": pid, "key": "cmd+down"})
        time.sleep(0.3)
        return focused

    put("One. ")
    at_caret = ask("capture-writing")
    written = ask("write-text", target=at_caret.get("target"), text=WORDS)
    after = area().get("value")
    report.check(
        "dictated words go in at the caret, emoji and Hebrew whole",
        at_caret.get("ok") is True
        and at_caret.get("has_selection") is False
        and written.get("ok") is True
        and after == "One. " + WORDS,
        [at_caret, written, after],
    )
    again = ask("write-text", target=at_caret.get("target"), text=WORDS)
    undone = ask("undo-writing", receipt=written.get("receipt"))
    after = area().get("value")
    report.check(
        "they go in once, and Undo takes out exactly them",
        again == {"ok": False, "error": "target_changed"}
        and undone.get("ok") is True
        and after == "One. ",
        [again, undone, after],
    )
    stale = ask("capture-writing")
    put("The user typed this. ")
    refused = ask("write-text", target=stale.get("target"), text=WORDS)
    after = area().get("value")
    report.check(
        "a field that changed since is left alone",
        stale.get("ok") is True
        and refused == {"ok": False, "error": "target_changed"}
        and after == "The user typed this. ",
        [stale, refused, after],
    )
    put("Old words")
    # The fixture has no Edit menu to give it Select All.
    session.ask({"cmd": "app-key", "pid": pid, "key": "cmd+shift+up"})
    time.sleep(0.3)
    selected = ask("capture-writing")
    replaced = ask("write-text", target=selected.get("target"), text="New words")
    between = area().get("value")
    restored = ask("undo-writing", receipt=replaced.get("receipt"))
    after = area().get("value")
    report.check(
        "a plain selection is replaced, and Undo brings it back",
        selected.get("has_selection") is True
        and replaced.get("ok") is True
        and between == "New words"
        and restored.get("ok") is True
        and after == "Old words",
        [selected, replaced, between, restored, after],
    )


def spoken_clicks(session: Session, report: Report, pid: int) -> None:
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
