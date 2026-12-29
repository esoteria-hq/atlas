"""What works only in the app in front: a spoken control's click (`front_only`), and dictation's
`capture-writing`, `write-text` and `undo-writing` (../contract.md).

mac-app-fixture.swift comes to the front here, which would take it from whoever runs this by hand,
so only CI runs it. `mac_app_driving.py` checks what a spoken click refuses behind other windows.
"""

from __future__ import annotations

import atexit
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from mac_app_driving import HERE, REPLY_SECONDS, Report, Session, find, fixture


def checks(binary: str) -> int:
    """The number of checks that failed."""
    report = Report()
    if not os.environ.get("CI"):
        report.skip("the app in front", "it takes the front, so only CI runs it")
        return 0
    session = Session(binary)
    try:
        if session.ask({"cmd": "permissions"}).get("accessibility") is True:
            in_front(session, report)
        else:
            report.check("Accessibility is granted, which every check here needs", False)
    finally:
        session.close()
    return report.failures


def in_front(session: Session, report: Report) -> None:
    for private in ("password", "code"):
        with fixture(front=private) as pid:
            if not fronted(session, report, pid):
                return
            refused = session.ask({"cmd": "capture-writing", "blocked": BLOCKED})
            report.check(
                f"dictation is refused in a {private} field",
                refused == {"ok": False, "error": "not_insertable"},
                refused,
            )
    for role in ("AXTextField", "AXTextArea"):
        with fixture(front=role) as pid:
            if not fronted(session, report, pid):
                return
            writing(session, report, pid, role)
            if role == "AXTextField":
                spoken_clicks(session, report, pid)
                state = session.ask({"cmd": "app-state", "pid": pid})
                aim = {
                    "snapshot": state.get("snapshot"),
                    "element": find(state, "AXTextArea").get("id"),
                }
                clicked = session.ask({"cmd": "app-click", "pid": pid, **aim})
                report.check(
                    "a chat's click puts the caret in a text view with no name",
                    clicked == {"ok": True, "via": "ax_focus"},
                    clicked,
                )
    with fixture(front="slow") as pid:
        if fronted(session, report, pid):
            slow_to_draw(session, report, pid)


def slow_to_draw(session: Session, report: Report, pid: int) -> None:
    """The first emoji an app draws can take it longer than macOS waits for its answer."""
    state = session.ask({"cmd": "app-state", "pid": pid})
    aim = {"snapshot": state.get("snapshot"), "element": find(state, "AXTextArea").get("id")}
    session.ask({"cmd": "app-set-value", "pid": pid, **aim, "value": "Meet "})
    session.ask({"cmd": "app-key", "pid": pid, "key": "cmd+down"})
    time.sleep(0.3)
    caret = session.ask({"cmd": "capture-writing", "blocked": BLOCKED})
    said = {"cmd": "write-text", "blocked": BLOCKED, "target": caret.get("target")}
    written = session.ask({**said, "text": "\U0001f44b"})
    after = find(session.ask({"cmd": "app-state", "pid": pid}), "AXTextArea").get("value")
    report.check(
        "words the app is slow to draw go in, and Atlas says so",
        written.get("ok") is True and after == "Meet \U0001f44b",
        [written, after],
    )


def fronted(session: Session, report: Report, pid: int) -> bool:
    deadline = time.monotonic() + REPLY_SECONDS
    while (now := session.ask({"cmd": "frontmost"})).get("pid") != pid:
        if time.monotonic() >= deadline:
            break
        time.sleep(0.1)
    return report.check("the fixture came to the front", now.get("pid") == pid, now)


# What Atlas always sends: a helper told of no blocked app or site refuses to write at all.
BLOCKED = {"apps": ["1Password"], "hosts": ["bank.example"]}


def writing(session: Session, report: Report, pid: int, role: str) -> None:
    """Dictation into a real field of this role: written, undone, and refused once it changed."""
    named = {"placeholder": "Type here"} if role == "AXTextField" else {}

    failed: list[str] = []

    def ask(cmd: str, **fields: Any) -> dict[str, Any]:
        return session.ask({"cmd": cmd, "blocked": BLOCKED, **fields})

    def now() -> str | None:
        return find(session.ask({"cmd": "app-state", "pid": pid}), role, **named).get("value")

    def check(name: str, passed: bool, **seen: Any) -> None:
        report.check(f"{role}: {name}", passed)
        if not passed:
            print(f"      {json.dumps(seen, ensure_ascii=False)}")
            failed.append(name)

    def put(text: str) -> None:
        """The field holds `text` alone, with the caret at its end."""
        state = session.ask({"cmd": "app-state", "pid": pid})
        aim = {"snapshot": state.get("snapshot"), "element": find(state, role, **named).get("id")}
        session.ask({"cmd": "app-set-value", "pid": pid, **aim, "value": text})
        session.ask({"cmd": "app-key", "pid": pid, "key": "cmd+down"})
        time.sleep(0.3)

    for kind, words in (
        ("plain words", "at three."),
        ("emoji and Hebrew", "\U0001f44b\U0001f3fd שלום"),
    ):
        put("Meet ")
        caret = ask("capture-writing")
        written = ask("write-text", target=caret.get("target"), text=words)
        after = now()
        check(
            f"{kind} go in at the caret",
            caret.get("has_selection") is False
            and written.get("ok") is True
            and after == "Meet " + words,
            caret=caret,
            written=written,
            after=after,
        )
        again = ask("write-text", target=caret.get("target"), text=words)
        undone = ask("undo-writing", receipt=written.get("receipt"))
        after = now()
        check(
            f"{kind} go in once, and Undo takes out exactly them",
            again == {"ok": False, "error": "target_changed"}
            and undone.get("ok") is True
            and after == "Meet ",
            again=again,
            undone=undone,
            after=after,
        )
    stale = ask("capture-writing")
    put("The user typed this. ")
    refused = ask("write-text", target=stale.get("target"), text="Late words")
    after = now()
    check(
        "one that changed since is left alone",
        stale.get("ok") is True
        and refused == {"ok": False, "error": "target_changed"}
        and after == "The user typed this. ",
        stale=stale,
        refused=refused,
        after=after,
    )
    for kind, words in (("plain words", "New words"), ("an emoji", "\U0001f44b\U0001f3fd שלום")):
        put("Old words")
        fonts = fonts_of(report_field(pid))
        # The fixture has no Edit menu to give it Select All.
        session.ask({"cmd": "app-key", "pid": pid, "key": "cmd+shift+up"})
        time.sleep(0.3)
        selected = ask("capture-writing")
        replaced = ask("write-text", target=selected.get("target"), text=words)
        between = now()
        restored = ask("undo-writing", receipt=replaced.get("receipt"))
        after = now()
        fonts_after = fonts_of(report_field(pid))
        check(
            f"a plain selection is replaced by {kind}, and Undo brings it back as it looked",
            selected.get("has_selection") is True
            and replaced.get("ok") is True
            and between == words
            and restored.get("ok") is True
            and after == "Old words"
            and fonts_after == fonts != [],
            selected=selected,
            replaced=replaced,
            between=between,
            restored=restored,
            after=after,
            fonts=[fonts, fonts_after],
        )
    if failed:
        print(report_field(pid))


def fonts_of(said: str) -> list[str]:
    return re.findall(r'AXFontName = "?([^";]+)', said)


def report_field(pid: int) -> str:
    """What macOS says of the field in focus."""
    said = subprocess.run([reporter(), str(pid)], capture_output=True, text=True, check=False)
    return said.stdout + said.stderr


@functools.cache
def reporter() -> str:
    """The report's program, built once for the run."""
    folder = tempfile.mkdtemp(prefix="atlas-field-report-")
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    binary = str(Path(folder) / "report")
    source = str(HERE / "mac-field-report.swift")
    subprocess.run(["swiftc", source, "-o", binary], check=True, capture_output=True)
    return binary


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
