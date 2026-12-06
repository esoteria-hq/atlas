"""Launching apps with the Windows helper's `app-resolve`, as ../contract.md says.

Notepad is launched twice, by the name the Start menu shows and by its executable, and closed each
time; Calculator by its launcher, `calc.exe`, then brought to the front, minimized and closed; then
`calc.exe` and `rundll32.exe` beside Character Map, all closed after.
"""

from __future__ import annotations

import ctypes
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import Any, Protocol, cast

from mac_app_driving import Report, is_app

NOTEPAD = "notepad.exe"
NOTEPAD_NAME = "Notepad"
CALCULATOR = "calc.exe"
CALCULATOR_NAME = "Calculator"
CHARACTER_MAP = "charmap.exe"
CHARACTER_MAP_NAME = "Character Map"
FRAME_HOST_NAME = "Application Frame Host"
SW_SHOWMINNOACTIVE = 7
SETTLE_SECONDS = 2.0


class Asks(Protocol):
    def ask(self, request: dict[str, Any]) -> dict[str, Any]: ...


def eventually(probe: Callable[[], Any], wanted: Callable[[Any], bool]) -> Any:
    """The probe's value once it is wanted, or its last value after SETTLE_SECONDS."""
    deadline = time.monotonic() + SETTLE_SECONDS
    while True:
        value = probe()
        if wanted(value) or time.monotonic() >= deadline:
            return value
        time.sleep(0.1)


def checks(session: Asks, report: Report) -> None:
    launch_notepad(session, report)
    launch_calculator(session, report)
    launch_beside_another_app(session, report)


def launch_calculator(session: Asks, report: Report) -> None:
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


def launch_beside_another_app(session: Asks, report: Report) -> None:
    """A launcher that exits takes only the app it opened, never one that showed meanwhile:
    Character Map started just before `calc.exe`, or a second after `rundll32.exe`, which opens
    none. Character Map and not Notepad, as Windows 11 opens Notepad in a running Notepad.
    Windows Server's `calc.exe` opens the classic "Windows Calculator", so any app but Character
    Map passes."""
    if session.ask({"cmd": "app-resolve", "name": CALCULATOR_NAME}).get("error") == "app_not_found":
        report.skip("a launch takes only the app its launcher opened", "Calculator isn't installed")
        return
    opened, seen = launch_beside(session, CALCULATOR, -0.1, {CHARACTER_MAP_NAME})
    report.check(
        "app-resolve calc.exe, Character Map opened 0.1 s before: never Character Map",
        opened.get("ok") is not True or opened["app"].get("name") != CHARACTER_MAP_NAME,
        seen,
    )
    opened, seen = launch_beside(session, "rundll32.exe", 1.0, {CHARACTER_MAP_NAME})
    report.check(
        "app-resolve rundll32.exe, which opens no app, fails with Character Map opened 1 s after",
        opened.get("ok") is not True,
        seen,
    )


def launch_beside(
    session: Asks, launcher: str, other_after: float, showing: set[str]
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


def launch_notepad(session: Asks, report: Report) -> None:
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


def notepad_pid(session: Asks, deadline: float) -> int | None:
    """Notepad's pid once app-list shows it, or None by the deadline."""
    while time.monotonic() < deadline:
        for app in session.ask({"cmd": "app-list"}).get("apps", []):
            if str(app.get("bundle_id", "")).lower() == NOTEPAD:
                return cast(int, app["pid"])
        time.sleep(0.5)
    return None


def running_pids(session: Asks) -> set[int]:
    return {app.get("pid") for app in session.ask({"cmd": "app-list"}).get("apps", [])}
