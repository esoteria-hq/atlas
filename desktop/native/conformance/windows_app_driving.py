"""Drive an app in the background with the Windows helper's app-* commands, as ../contract.md says.

The app is windows-app-fixture/, built here with the .NET SDK: a window behind every other that
never activates; `window-text` reads it too (`windows_window_text.py`). Notepad is launched by
`app-resolve` twice, by the name the Start menu shows and by its executable, and closed each time;
Calculator by its launcher, `calc.exe`, then brought to the front, minimized and closed; then
`calc.exe` and `rundll32.exe` beside Character Map, all closed after.
Without the .NET SDK the checks say so and skip the fixture. Posted keys and clicks land after the
helper answers, so their effects are read back until they show, for up to two seconds.
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any, cast

import windows_window_text
from mac_app_driving import CANVAS, REPLY_SECONDS, Report, find, is_app, jpeg_size, middle

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "windows-app-fixture" / "AtlasAppFixture.csproj"
NOTEPAD = "notepad.exe"
NOTEPAD_NAME = "Notepad"
CALCULATOR = "calc.exe"
CALCULATOR_NAME = "Calculator"
CHARACTER_MAP = "charmap.exe"
CHARACTER_MAP_NAME = "Character Map"
FRAME_HOST_NAME = "Application Frame Host"
SW_SHOWMINNOACTIVE = 7
SETTLE_SECONDS = 2.0
# How long the freshly built fixture may take to show its window: on GitHub's windows-11-arm image
# 20261127.230.1 it took longer than REPLY_SECONDS (helpers run 47358351429), as Notepad's first
# launch there did.
STARTS_SECONDS = 60
EVENTS = {"ok": True, "via": "events"}
AX = {"ok": True, "via": "ax"}
AX_PRESS = {"ok": True, "via": "ax_press"}
# Each kind of text Atlas types: punctuation, accents, CJK and an emoji (two UTF-16 units).
UNICODE_TEXT = "a\u2014\u00e9\u00fc\u5317\u4eac\U0001f600"
# subprocess.CREATE_NO_WINDOW, which Python defines on Windows alone.
CREATE_NO_WINDOW = 0x08000000


def lines_of(stream: IO[bytes]) -> queue.Queue[bytes]:
    """The stream's lines as they arrive, read on a thread: Windows can't select() on a pipe."""
    lines: queue.Queue[bytes] = queue.Queue()

    def read() -> None:
        for line in iter(stream.readline, b""):
            lines.put(line)

    threading.Thread(target=read, daemon=True).start()
    return lines


class Session:
    """One helper process kept open, since an app-state's element ids live in it. Started and
    written to as the app does: in a hidden console of its own, which has the PC's code page and
    not this one's, and with JSON's text as UTF-8, as JSON.stringify leaves it."""

    def __init__(self, binary: str) -> None:
        self.process = subprocess.Popen(
            [binary],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
        )
        self.lines = lines_of(cast(IO[bytes], self.process.stdout))
        self.watch: fixture | None = None
        self.foreground: tuple[Report, int, int | None] | None = None
        self.foreground_failed = False
        self.sequence = 0

    def ask(self, request: dict[str, Any]) -> dict[str, Any]:
        """Check each request's foreground and the fixture's activation events, including brief
        activations that a later frontmost read would miss. Never changes the foreground."""
        self.sequence += 1
        label = f"{self.sequence}: {request.get('cmd')}"
        if self.watch:
            self.watch.begin(label)
        reply = self._ask(request)
        if self.foreground and not self.foreground_failed:
            report, pid, expected = self.foreground
            if reply.get("via") == "events":
                time.sleep(0.05)
            after = self._ask({"cmd": "frontmost"})
            activated = self.watch.activations() if self.watch else []
            if after.get("pid") != expected or after.get("pid") == pid or activated:
                self.foreground_failed = True
                report.check(
                    "each request keeps the app in the background: first violation",
                    False,
                    {"request": label, "foreground": after, "activations": activated},
                )
        return reply

    def _ask(self, request: dict[str, Any]) -> dict[str, Any]:
        """The reply to one request; key events are skipped. Empty when the helper is silent."""
        stdin = cast(IO[bytes], self.process.stdin)
        stdin.write((json.dumps(request, ensure_ascii=False) + "\n").encode())
        stdin.flush()
        deadline = time.monotonic() + REPLY_SECONDS
        while True:
            try:
                line = self.lines.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                return {}
            reply = cast(dict[str, Any], json.loads(line))
            if "event" not in reply:
                return reply

    def close(self) -> None:
        cast(IO[bytes], self.process.stdin).close()
        self.process.wait(timeout=10)


def eventually(probe: Callable[[], Any], wanted: Callable[[Any], bool]) -> Any:
    """The probe's value once it is wanted, or its last value after SETTLE_SECONDS."""
    deadline = time.monotonic() + SETTLE_SECONDS
    while True:
        value = probe()
        if wanted(value) or time.monotonic() >= deadline:
            return value
        time.sleep(0.1)


def checks(binary: str) -> int:
    """Live app-* checks; the number that failed."""
    report = Report()
    session = Session(binary)
    try:
        if shutil.which("dotnet") is None:
            report.skip(
                "driving an app", "the .NET SDK (dotnet) is not on PATH to build the fixture"
            )
        else:
            app = fixture()
            with app as pid:
                session.watch = app
                drive(session, report, pid)
                session.watch = None
                session.foreground = None
            windows_window_text.web_browsers(session, report, lambda: fixture(short_folder=True))
        launch_notepad(session, report)
        launch_calculator(session, report)
        launch_beside_another_app(session, report)
    finally:
        session.close()
    return report.failures


def launch_calculator(session: Session, report: Report) -> None:
    """On Windows 11 `calc.exe` starts the Store app (`CalculatorApp.exe`) and exits, and the
    window is an ApplicationFrameHost frame holding Calculator's own window until it is
    minimized. Windows Server's Calculator is `calc.exe` itself, with no frame to check."""
    found = session.ask({"cmd": "app-resolve", "name": CALCULATOR_NAME})
    if found.get("error") == "app_not_found":
        report.skip("app-resolve launches Calculator", "Calculator isn't installed")
        return
    if found.get("ok") is True:
        report.skip("app-resolve launches Calculator", "Calculator is already open")
        return
    before = running_pids(session)
    began = time.monotonic()
    opened = session.ask({"cmd": "app-resolve", "bundle_id": CALCULATOR, "launch": True})
    took = {"answer": opened, "seconds": round(time.monotonic() - began, 1)}
    listed = eventually(
        lambda: session.ask({"cmd": "app-list"}).get("apps", []),
        lambda apps: any(a.get("pid") not in before for a in apps),
    )
    fresh = {cast(int, a["pid"]): a for a in listed if a.get("pid") not in before}
    app = cast(dict[str, Any], opened.get("app") or {})
    report.check(
        "app-resolve launches an app whose launcher hands it to another process",
        opened.get("ok") is True
        and opened.get("launched") is True
        and app.get("pid") in fresh
        and app.get("name") == fresh[app["pid"]].get("name") != FRAME_HOST_NAME,
        {**took, "opened": [a.get("name") for a in fresh.values()]},
    )
    stores = [
        pid
        for pid, each in fresh.items()
        if each.get("name") == CALCULATOR_NAME and str(each.get("bundle_id")).lower() != CALCULATOR
    ]
    if stores:
        store = stores[0]
        # The launch can answer while Calculator's window is cloaked, before its frame shows it.
        window = eventually(
            lambda: (
                session.ask({"cmd": "app-screenshot", "pid": store}).get("window", {}).get("id")
            ),
            lambda found: isinstance(found, int),
        )
        fronted = isinstance(window, int) and to_front(window)
        if isinstance(window, int) and sys.platform == "win32":
            ctypes.WinDLL("user32").ShowWindow(ctypes.c_void_p(window), SW_SHOWMINNOACTIVE)
        # The frame lets go of Calculator's window a moment after it minimizes.
        minimized = eventually(
            lambda: session.ask({"cmd": "app-list"}).get("apps", []),
            lambda apps: any(a.get("name") == FRAME_HOST_NAME for a in apps),
        )
        report.check(
            "app-list names a minimized Store app by its own name, never its frame's host",
            [(a.get("name"), a.get("hidden")) for a in minimized if a.get("pid") == store]
            == [(CALCULATOR_NAME, True)]
            and not any(a.get("name") == FRAME_HOST_NAME for a in minimized),
            {"minimized": window, "apps": ", ".join(sorted(str(a.get("name")) for a in minimized))},
        )
        front = eventually(
            lambda: session.ask({"cmd": "frontmost"}), lambda r: r.get("app") == FRAME_HOST_NAME
        )
        in_front = "frontmost names a minimized Store app's empty frame in front by its app or none"
        if fronted and foreground() == window:
            report.check(in_front, front.get("app") in (CALCULATOR_NAME, None), front)
        else:
            report.skip(in_front, "Calculator's minimized frame wasn't in front")
    for pid in fresh:
        os.kill(pid, signal.SIGTERM)
    eventually(lambda: running_pids(session), lambda pids: not pids & fresh.keys())


def launch_beside_another_app(session: Session, report: Report) -> None:
    """A launcher that exits takes only the app it opened, never one that showed meanwhile:
    Character Map started just before `calc.exe`, or a second after `rundll32.exe`, which opens
    none. Character Map and not Notepad, as Windows 11 opens Notepad in a running Notepad."""
    if session.ask({"cmd": "app-resolve", "name": CALCULATOR_NAME}).get("error") == "app_not_found":
        report.skip("a launch takes only the app its launcher opened", "Calculator isn't installed")
        return
    opened, seen = launch_beside(session, CALCULATOR, -0.1, {CHARACTER_MAP_NAME, CALCULATOR_NAME})
    report.check(
        "app-resolve calc.exe, Character Map opened 0.1 s before: Calculator or a failure",
        opened.get("ok") is not True or opened["app"].get("name") == CALCULATOR_NAME,
        seen,
    )
    opened, seen = launch_beside(session, "rundll32.exe", 1.0, {CHARACTER_MAP_NAME})
    report.check(
        "app-resolve rundll32.exe, which opens no app, fails with Character Map opened 1 s after",
        opened.get("ok") is not True,
        seen,
    )


def launch_beside(
    session: Session, launcher: str, other_after: float, showing: set[str]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The launcher's app-resolve, with Character Map started that many seconds after the request
    (before it when negative), and the apps that came up once those `showing` have; then closes
    them."""
    before = running_pids(session)
    if other_after < 0:
        subprocess.Popen([CHARACTER_MAP])
        time.sleep(-other_after)
    else:
        threading.Timer(other_after, lambda: subprocess.Popen([CHARACTER_MAP])).start()
    began = time.monotonic()
    opened = session.ask({"cmd": "app-resolve", "bundle_id": launcher, "launch": True})
    took = round(time.monotonic() - began, 1)
    listed = eventually(
        lambda: session.ask({"cmd": "app-list"}).get("apps", []),
        lambda apps: showing <= {a.get("name") for a in apps if a.get("pid") not in before},
    )
    fresh = {cast(int, a["pid"]): a.get("name") for a in listed if a.get("pid") not in before}
    for pid in fresh:
        os.kill(pid, signal.SIGTERM)
    eventually(lambda: running_pids(session), lambda pids: not pids & fresh.keys())
    return opened, {"answer": opened, "seconds": took, "opened": list(fresh.values())}


def to_front(window: int) -> bool:
    """Brings the window to the front through the front window's input queue, as Windows lets a
    background process do; whether it is in front."""
    if sys.platform != "win32":
        return False
    user32 = ctypes.WinDLL("user32")
    mine = ctypes.WinDLL("kernel32").GetCurrentThreadId()
    theirs = user32.GetWindowThreadProcessId(ctypes.c_void_p(foreground()), None)
    user32.AttachThreadInput(mine, theirs, True)
    user32.SetForegroundWindow(ctypes.c_void_p(window))
    user32.AttachThreadInput(mine, theirs, False)
    return foreground() == window


def foreground() -> int | None:
    if sys.platform != "win32":
        return None
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    return cast(int | None, user32.GetForegroundWindow())


def launch_notepad(session: Session, report: Report) -> None:
    listed = session.ask({"cmd": "app-list"}).get("apps", [])
    if any(str(app.get("bundle_id", "")).lower() == NOTEPAD for app in listed):
        report.skip("app-resolve launches an app", "Notepad is already open")
        return
    absent = session.ask({"cmd": "app-resolve", "bundle_id": NOTEPAD})
    report.check(
        "app-resolve names an installed app that isn't running",
        absent == {"ok": False, "error": "app_not_running"},
        absent,
    )
    by_name = session.ask({"cmd": "app-resolve", "name": NOTEPAD_NAME})
    report.check(
        "app-resolve finds an installed app by the name the Start menu shows",
        by_name == {"ok": False, "error": "app_not_running"},
        by_name,
    )
    began = time.monotonic()
    opened = session.ask({"cmd": "app-resolve", "name": NOTEPAD_NAME, "launch": True})
    took: dict[str, Any] = {"answer": opened, "seconds": round(time.monotonic() - began, 1)}
    if opened.get("ok") is not True:
        # A launch past the helper's 10 s answers automation_failed and may still open: how long
        # Notepad took tells a slow cold start from a launch that failed.
        late = notepad_pid(session, began + 60)
        took["notepad_showed_after"] = late and round(time.monotonic() - began, 1)
        if late:
            os.kill(late, signal.SIGTERM)
            eventually(lambda: running_pids(session), lambda pids: late not in pids)
    if opened.get("ok") is True:
        pid = opened["app"]["pid"]
        listed = session.ask({"cmd": "app-list"}).get("apps", [])
        names = [opened["app"].get("name"), *[a.get("name") for a in listed if a.get("pid") == pid]]
        report.check(
            "app-resolve and app-list name an app as the Start menu does",
            names == [NOTEPAD_NAME, NOTEPAD_NAME]
            and str(opened["app"].get("bundle_id")).lower() == NOTEPAD,
            {"resolved": opened, "listed": names[1:]},
        )
        os.kill(pid, signal.SIGTERM)
        eventually(lambda: running_pids(session), lambda pids: pid not in pids)
    report.check(
        "app-resolve launches an app it found by name",
        opened.get("ok") is True and opened.get("launched") is True,
        took,
    )
    launched = session.ask({"cmd": "app-resolve", "bundle_id": NOTEPAD, "launch": True})
    report.check(
        "app-resolve launches an app without bringing it to the front",
        launched.get("ok") is True
        and launched.get("launched") is True
        and is_app(launched.get("app"))
        and launched["app"].get("active") is False,
        launched,
    )
    if launched.get("ok") is True:
        os.kill(launched["app"]["pid"], signal.SIGTERM)


def notepad_pid(session: Session, deadline: float) -> int | None:
    """Notepad's pid once app-list shows it, or None by the deadline."""
    while time.monotonic() < deadline:
        for app in session.ask({"cmd": "app-list"}).get("apps", []):
            if str(app.get("bundle_id", "")).lower() == NOTEPAD:
                return cast(int, app["pid"])
        time.sleep(0.5)
    return None


def running_pids(session: Session) -> set[int]:
    return {app.get("pid") for app in session.ask({"cmd": "app-list"}).get("apps", [])}


class fixture:
    """The fixture app, built and running; its pid while inside the block. `short_folder` runs it
    from its folder's 8.3 short name, as GitHub's Windows runner does (its temp folder is under
    RUNNER~1)."""

    def __init__(self, short_folder: bool = False) -> None:
        self.short_folder = short_folder

    def __enter__(self) -> int:
        self.folder = tempfile.TemporaryDirectory(
            prefix="atlas-app-fixture-", ignore_cleanup_errors=True
        )
        subprocess.run(
            ["dotnet", "build", str(FIXTURE), "-c", "Release", "-o", self.folder.name, "--nologo"],
            check=True,
            capture_output=True,
        )
        folder = self.folder.name
        if self.short_folder:
            folder = windows_window_text.powershell(
                "(New-Object -ComObject Scripting.FileSystemObject).GetFolder("
                f"'{folder.replace("'", "''")}').ShortPath"
            ).strip()
        self.exe = os.path.join(folder, "AtlasAppFixture.exe")
        self.process = subprocess.Popen(
            [self.exe],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        began = time.monotonic()
        try:
            self.lines = lines_of(cast(IO[bytes], self.process.stdout))
            self.activated: list[str] = []
            while (
                line := self.lines.get(timeout=max(0.0, began + STARTS_SECONDS - time.monotonic()))
                .decode()
                .strip()
            ) != "ready":
                if line.startswith("activated "):
                    self.activated.append(line.removeprefix("activated "))
        except queue.Empty:
            self.__exit__()
            raise RuntimeError("the fixture app never showed its window") from None
        print(f"the fixture app showed its window in {time.monotonic() - began:.1f} s", flush=True)
        return self.process.pid

    def begin(self, label: str) -> None:
        """The fixture acknowledges the request label before the helper acts, so an activation
        is attributed to the request that caused it without altering window behavior."""
        stream = cast(IO[bytes], self.process.stdin)
        stream.write((label + "\n").encode())
        stream.flush()
        deadline = time.monotonic() + REPLY_SECONDS
        while True:
            try:
                line = (
                    self.lines.get(timeout=max(0.0, deadline - time.monotonic())).decode().strip()
                )
            except queue.Empty:
                raise RuntimeError("the fixture didn't acknowledge the foreground probe") from None
            if line == "watch " + label:
                return
            if line.startswith("activated "):
                self.activated.append(line.removeprefix("activated "))

    def activations(self) -> list[str]:
        """Every activation since the previous check, collected continuously by the fixture."""
        while True:
            try:
                line = self.lines.get_nowait().decode().strip()
            except queue.Empty:
                break
            if line.startswith("activated "):
                self.activated.append(line.removeprefix("activated "))
        found, self.activated = self.activated, []
        return found

    def __exit__(self, *_: object) -> None:
        cast(IO[bytes], self.process.stdin).close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
        self.folder.cleanup()


def drive(session: Session, report: Report, pid: int) -> None:
    front = session.ask({"cmd": "frontmost"})
    session.foreground = (report, pid, front.get("pid"))
    resolved = session.ask({"cmd": "app-resolve", "bundle_id": "AtlasAppFixture.exe"})
    report.check(
        "app-resolve finds a running app by its executable",
        resolved.get("ok") is True
        and resolved.get("app", {}).get("pid") == pid
        and resolved.get("launched") is False,
        resolved,
    )
    mismatched = session.ask({"cmd": "app-state", "pid": pid, "expected_bundle_id": NOTEPAD})
    report.check(
        "app-state refuses a PID belonging to a different app",
        mismatched == {"ok": False, "error": "app_changed"},
        mismatched,
    )
    state = session.ask(
        {"cmd": "app-state", "pid": pid, "expected_bundle_id": "atlasappfixture.exe"}
    )
    window = state.get("window", {})
    report.check(
        "app-state gives the window, its canvas scale and a snapshot",
        state.get("ok") is True
        and window.get("title") == "Atlas conformance fixture"
        and window.get("subrole") == "standard"
        and isinstance(window.get("id"), int)
        and abs(
            state.get("scale", 0) - min(CANVAS[0] / window["width"], CANVAS[1] / window["height"])
        )
        < 1e-6
        and isinstance(state.get("snapshot"), str)
        and state.get("truncated") is False
        and state.get("app", {}).get("active") is False,
        {key: state.get(key) for key in ("window", "scale", "snapshot", "truncated")},
    )
    field = find(state, "Edit", title="Type here")
    secret = find(state, "Edit", subrole="password")
    button = find(state, "Button", title="Count")
    if not report.check(
        "app-state lists the field, the password field, the button and the text, with ids",
        all("id" in e and "frame" in e for e in (field, secret, button))
        and find(state, "Text", title="Pressed 0") != {}
        and str(find(state, "Edit", title="Long text").get("value", "")).startswith(
            "Atlas conformance line 0"
        ),
        state.get("elements"),
    ):
        return
    report.check(
        "app-state never reads a password field", "fixture-password" not in json.dumps(state)
    )
    windows_window_text.window_text(session, report, pid, state)
    target = {"pid": pid, "window": window["id"]}
    typing(session, report, pid, target, {"snapshot": state["snapshot"]}, field, secret)
    unicode_typing(session, report, pid, target)
    text_selection(session, report, pid, target)
    clicks(session, report, pid, target)
    values_and_scrolling(session, report, pid, target)
    horizontal_scroll(session, report, pid, target)
    picture(session, report, target)
    refusals(session, report, pid, target, state)
    windows_window_text.window_text_cap(session, report, pid, target)
    after = session.ask({"cmd": "frontmost"})
    report.check(
        "the app stayed in the background throughout",
        after.get("pid") == front.get("pid") != pid
        and session.ask({"cmd": "app-state", "pid": pid}).get("app", {}).get("active") is False,
        after,
    )


def value_of(session: Session, pid: int, role: str, **fields: Any) -> Any:
    """The element's value in a new app-state, which replaces the app's earlier snapshot."""
    return find(session.ask({"cmd": "app-state", "pid": pid}), role, **fields).get("value")


def typing(
    session: Session,
    report: Report,
    pid: int,
    target: dict[str, Any],
    snapshot: dict[str, Any],
    field: dict[str, Any],
    secret: dict[str, Any],
) -> None:
    typed = session.ask(
        {"cmd": "app-type", **target, **snapshot, "element": field["id"], "text": "hello"}
    )
    report.check("app-type writes into an element", typed == AX, typed)
    refused = session.ask(
        {"cmd": "app-type", **target, **snapshot, "element": secret["id"], "text": "x"}
    )
    report.check(
        "app-type refuses a password field",
        refused == {"ok": False, "error": "secure_field"},
        refused,
    )
    keyed = session.ask({"cmd": "app-key", "pid": pid, "key": "z"})
    report.check("app-key posts a key", keyed == EVENTS, keyed)
    shifted = session.ask({"cmd": "app-key", "pid": pid, "key": "shift+z"})
    report.check("app-key posts a key with Shift", shifted == EVENTS, shifted)
    held = session.ask({"cmd": "app-key", "pid": pid, "key": "ctrl+a"})
    report.check(
        "app-key refuses Ctrl, which a background window can't be sent",
        held == {"ok": False, "error": "modifiers_unsupported"},
        held,
    )
    value = eventually(
        lambda: value_of(session, pid, "Edit", title="Type here"), lambda v: v == "hellozZ"
    )
    report.check(
        "the background app's field took the text and the keys",
        value == "hellozZ",
        {"value": value},
    )
    focused = session.ask({"cmd": "app-click", **target, **middle(field)})
    report.check(
        "app-click at a field's point selects its caret without focus", focused == AX, focused
    )
    more = session.ask({"cmd": "app-type", "pid": pid, "text": "!"})
    report.check("app-type without an element writes into the clicked field", more == AX, more)
    value = eventually(
        lambda: value_of(session, pid, "Edit", title="Type here"), lambda v: "!" in str(v)
    )
    report.check(
        "the clicked field holds the typed text at the caret", value == "hellozZ!", {"value": value}
    )


def unicode_typing(session: Session, report: Report, pid: int, target: dict[str, Any]) -> None:
    state = session.ask({"cmd": "app-state", "pid": pid})
    aimed = {
        "snapshot": state.get("snapshot"),
        "element": find(state, "Edit", title="Type here").get("id"),
    }
    set_value = session.ask({"cmd": "app-set-value", **target, **aimed, "value": UNICODE_TEXT})
    value = eventually(
        lambda: value_of(session, pid, "Edit", title="Type here"), lambda v: v == UNICODE_TEXT
    )
    report.check(
        "app-set-value writes non-ASCII text as it was sent",
        set_value == AX and value == UNICODE_TEXT,
        {"reply": set_value, "value": value},
    )
    state = session.ask({"cmd": "app-state", "pid": pid})
    aimed = {
        "snapshot": state.get("snapshot"),
        "element": find(state, "Edit", title="Type here").get("id"),
    }
    typed = session.ask({"cmd": "app-type", **target, **aimed, "text": UNICODE_TEXT})
    value = eventually(
        lambda: value_of(session, pid, "Edit", title="Type here"),
        lambda v: v == UNICODE_TEXT * 2,
    )
    report.check(
        "app-type writes non-ASCII text as it was sent",
        typed == AX and value == UNICODE_TEXT * 2,
        {"reply": typed, "value": value},
    )


def text_selection(session: Session, report: Report, pid: int, target: dict[str, Any]) -> None:
    state = session.ask({"cmd": "app-state", "pid": pid})
    field = find(state, "Edit", title="Type here")
    aimed = {"snapshot": state.get("snapshot"), "element": field.get("id")}
    session.ask({"cmd": "app-set-value", **target, **aimed, "value": "alpha beta gamma"})
    point = {"x": field["frame"]["x"] + 2, "y": middle(field)["y"]}
    double = session.ask({"cmd": "app-click", **target, **point, "clicks": 2})
    typed = session.ask({"cmd": "app-type", "pid": pid, "text": "picked"})
    value = value_of(session, pid, "Edit", title="Type here")
    report.check(
        "a background double click selects the word for replacement",
        double == AX and typed == AX and value == "picked beta gamma",
        {"reply": double, "value": value},
    )
    single = session.ask({"cmd": "app-click", **target, **point})
    session.ask({"cmd": "app-type", "pid": pid, "text": "start "})
    value = value_of(session, pid, "Edit", title="Type here")
    report.check(
        "a background point click places the insertion caret",
        single == AX and value == "start picked beta gamma",
        {"reply": single, "value": value},
    )
    end = {"x": field["frame"]["x"] + field["frame"]["width"] - 6, "y": point["y"]}
    drag = session.ask({"cmd": "app-drag", **target, "from": point, "to": end})
    session.ask({"cmd": "app-type", "pid": pid, "text": "dragged"})
    value = value_of(session, pid, "Edit", title="Type here")
    report.check(
        "a background text drag selects the range for replacement",
        drag == AX and value == "dragged",
        {"reply": drag, "value": value},
    )
    state = session.ask({"cmd": "app-state", "pid": pid})
    read_only = find(state, "Edit", title="Read only")
    aimed = {"snapshot": state.get("snapshot"), "element": read_only.get("id")}
    insert = session.ask({"cmd": "app-type", **target, **aimed, "text": "changed"})
    replace = session.ask({"cmd": "app-set-value", **target, **aimed, "value": "changed"})
    report.check(
        "native read-only EDIT fields reject both write paths",
        insert == {"ok": False, "error": "not_insertable"}
        and replace == {"ok": False, "error": "not_settable"}
        and value_of(session, pid, "Edit", title="Read only") == "Keep this value",
        {"insert": insert, "replace": replace},
    )


def clicks(session: Session, report: Report, pid: int, target: dict[str, Any]) -> None:
    state = session.ask({"cmd": "app-state", "pid": pid})
    button = find(state, "Button", title="Count")
    aimed = {"snapshot": state.get("snapshot"), "element": button.get("id")}
    pressed = session.ask({"cmd": "app-click", **target, **aimed})
    report.check("app-click presses an element", pressed == AX_PRESS, pressed)
    at_point = session.ask({"cmd": "app-click", **target, **middle(button)})
    report.check(
        "app-click at a point presses what's there, behind other windows",
        at_point == AX_PRESS,
        at_point,
    )
    action = session.ask({"cmd": "app-action", **target, **aimed, "action": "Invoke"})
    report.check("app-action performs an element's action", action == AX, action)
    unsupported = session.ask({"cmd": "app-action", **target, **aimed, "action": "NoSuchAction"})
    report.check(
        "app-action refuses an action the element doesn't have",
        unsupported == {"ok": False, "error": "action_unsupported"},
        unsupported,
    )
    label = eventually(
        lambda: find(session.ask({"cmd": "app-state", "pid": pid}), "Text", title="Pressed 3"),
        lambda found: found != {},
    )
    report.check("the button was pressed three times", label != {})
    double = session.ask({"cmd": "app-click", **target, **middle(button), "clicks": 2})
    label = eventually(
        lambda: find(session.ask({"cmd": "app-state", "pid": pid}), "Text", title="Pressed 5"),
        lambda found: found != {},
    )
    report.check(
        "app-click twice invokes the button twice without mouse activation",
        double == AX_PRESS and label != {},
        double,
    )
    state = session.ask({"cmd": "app-state", "pid": pid})
    disabled = find(state, "Button", title="Disabled")
    aimed = {"snapshot": state.get("snapshot"), "element": disabled.get("id")}
    disabled_click = session.ask({"cmd": "app-click", **target, **aimed})
    disabled_action = session.ask({"cmd": "app-action", **target, **aimed, "action": "Invoke"})
    report.check(
        "a disabled native Button rejects click and Invoke without pressing it",
        disabled_click == disabled_action == {"ok": False, "error": "input_failed"}
        and find(session.ask({"cmd": "app-state", "pid": pid}), "Text", title="Pressed 5") != {},
        {"click": disabled_click, "invoke": disabled_action},
    )
    moved = session.ask({"cmd": "app-move", **target, **middle(button)})
    report.check("app-move posts a hover", moved == EVENTS, moved)
    to = {"x": middle(button)["x"] + 30, "y": middle(button)["y"]}
    dragged = session.ask({"cmd": "app-drag", **target, "from": middle(button), "to": to})
    report.check(
        "dragging a button is refused without posting activating mouse-down",
        dragged == {"ok": False, "error": "input_failed"},
        dragged,
    )


def top_line(session: Session, pid: int) -> int | None:
    """The long text's first visible line, as the fixture's label shows it."""
    for element in session.ask({"cmd": "app-state", "pid": pid}).get("elements", []):
        shown = re.fullmatch(r"Top line (\d+)", str(element.get("title", "")))
        if element.get("role") == "Text" and shown:
            return int(shown.group(1))
    return None


def values_and_scrolling(
    session: Session, report: Report, pid: int, target: dict[str, Any]
) -> None:
    state = session.ask({"cmd": "app-state", "pid": pid})
    text = find(state, "Edit", title="Long text")
    fresh = {"snapshot": state.get("snapshot"), "element": text.get("id")}
    long_text = "\r\n".join(f"Set by Atlas {n}" for n in range(300))
    set_value = session.ask({"cmd": "app-set-value", **target, **fresh, "value": long_text})
    report.check("app-set-value sets an element's value", set_value == AX, set_value)
    value = str(value_of(session, pid, "Edit", title="Long text"))
    report.check(
        "the text holds the value set", value.startswith("Set by Atlas 0"), {"value": value}
    )
    point = {"x": middle(text)["x"], "y": text.get("frame", {}).get("y", 0) + 40}
    before = top_line(session, pid)
    down = session.ask({"cmd": "app-scroll", **target, **point, "direction": "down", "amount": 10})
    report.check("app-scroll scrolls native EDIT without focus", down == AX, down)
    after = eventually(lambda: top_line(session, pid), lambda line: (line or 0) > (before or 0))
    report.check(
        "the text scrolled down in the background",
        before is not None and after is not None and after > before,
        {"before": before, "after": after},
    )
    up = session.ask({"cmd": "app-scroll", **target, **point, "direction": "up", "amount": 50})
    top = eventually(lambda: top_line(session, pid), lambda line: line == 0)
    report.check(
        "app-scroll back up reaches the top", up == AX and top == 0, {"reply": up, "top": top}
    )


def horizontal_scroll(session: Session, report: Report, pid: int, target: dict[str, Any]) -> None:
    state = session.ask({"cmd": "app-state", "pid": pid})
    text = find(state, "Edit", title="Long text")
    session.ask(
        {
            "cmd": "app-set-value",
            **target,
            "snapshot": state.get("snapshot"),
            "element": text.get("id"),
            "value": "wide column " * 100,
        }
    )
    point = middle(text)

    def position() -> int:
        state = session.ask({"cmd": "app-state", "pid": pid})
        for element in state.get("elements", []):
            found = re.fullmatch(r"Left position (\d+)", str(element.get("title", "")))
            if found:
                return int(found[1])
        return -1

    right = session.ask(
        {"cmd": "app-scroll", **target, **point, "direction": "right", "amount": 10}
    )
    moved = eventually(position, lambda value: value > 0)
    left = session.ask({"cmd": "app-scroll", **target, **point, "direction": "left", "amount": 50})
    returned = eventually(position, lambda value: value == 0)
    report.check(
        "native EDIT horizontal scrolling moves and returns without focus",
        right == left == AX and moved > 0 and returned == 0,
        {"right": right, "left": left, "moved": moved, "returned": returned},
    )


def picture(session: Session, report: Report, target: dict[str, Any]) -> None:
    shot = session.ask({"cmd": "app-screenshot", **target})
    image = cast(dict[str, Any], shot.get("image") or {})
    size = None
    if image.get("media_type") == "image/jpeg":
        size = jpeg_size(base64.b64decode(str(image.get("data", ""))))
    report.check(
        "app-screenshot draws the window, behind others, into the 1280x800 canvas",
        shot.get("ok") is True
        and size == CANVAS
        and (shot.get("width"), shot.get("height")) == CANVAS
        and shot.get("window", {}).get("id") == target["window"],
        shot,
    )


def refusals(
    session: Session, report: Report, pid: int, target: dict[str, Any], old: dict[str, Any]
) -> None:
    latest = session.ask({"cmd": "app-state", "pid": pid, "menus": True})
    report.check("app-state takes the menu bar too", latest.get("ok") is True, latest.get("ok"))
    button = find(latest, "Button", title="Count")
    expired = session.ask(
        {
            "cmd": "app-action",
            **target,
            "snapshot": old["snapshot"],
            "element": button.get("id", 0),
            "action": "Invoke",
        }
    )
    report.check(
        "an older snapshot's element is refused",
        expired == {"ok": False, "error": "snapshot_expired"},
        expired,
    )
    missing = session.ask(
        {
            "cmd": "app-action",
            **target,
            "snapshot": latest.get("snapshot"),
            "element": 100000,
            "action": "Invoke",
        }
    )
    report.check(
        "an element outside the snapshot is refused",
        missing == {"ok": False, "error": "element_not_found"},
        missing,
    )
    wrong = session.ask({"cmd": "app-state", "pid": pid, "window": 1})
    report.check(
        "a window the app doesn't show is refused",
        wrong == {"ok": False, "error": "window_not_found"},
        wrong,
    )
    outside = session.ask({"cmd": "app-click", **target, "x": CANVAS[0] - 1, "y": CANVAS[1] - 1})
    report.check(
        "a point past the drawn window is refused",
        outside == {"ok": False, "error": "outside_window"},
        outside,
    )
    waits: list[tuple[dict[str, Any], float]] = []
    for _ in range(5):
        started = time.perf_counter()
        waited = session.ask({"cmd": "app-wait", "ms": 300})
        waits.append((waited, time.perf_counter() - started))
    report.check(
        "app-wait answers after its pause in each of five requests",
        all(reply == {"ok": True} and elapsed >= 0.3 for reply, elapsed in waits),
        {
            "seconds": [round(elapsed, 6) for _, elapsed in waits],
            "clock": time.get_clock_info("perf_counter").implementation,
            "resolution": time.get_clock_info("perf_counter").resolution,
        },
    )
