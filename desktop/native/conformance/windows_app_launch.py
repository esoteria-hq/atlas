"""Launching apps with the Windows helper's `app-resolve`, as ../contract.md says.

Notepad is launched twice, by the name the Start menu shows and by its executable, and closed each
time; Calculator by its launcher, `calc.exe`, then brought to the front, minimized, brought back
from behind Character Map and closed; then `calc.exe` and `rundll32.exe` beside Character Map and
`powercfg.exe` beside Settings, all closed after.
"""

from __future__ import annotations

import ctypes
import json
import os
import queue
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
SETTINGS_NAME = "Settings"
SW_SHOWMINNOACTIVE = 7
SW_RESTORE = 9
SETTLE_SECONDS = 2.0


class Asks(Protocol):
    # The helper's lines as they arrive, events among them.
    lines: queue.Queue[bytes]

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
    before = process_ids()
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
        window = window_of(session, store)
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
        # Only once it was in front: Windows announces no foreground for the restored frame of a
        # Store app that never was (measured on the dev VM, 2026-12-06).
        restored = "watch-focus names a minimized Store app brought back to the front"
        if fronted and (events := focus_on_restore(session, cast(int, window))) is not None:
            report.check(restored, ("focus.app", CALCULATOR_NAME) in events, events)
        else:
            report.skip(restored, "Character Map or Calculator didn't come to the front")
    for pid in fresh:
        os.kill(pid, signal.SIGTERM)
    eventually(lambda: running_pids(session), lambda pids: not pids & fresh.keys())


def focus_on_restore(session: Asks, window: int) -> list[tuple[str, Any]] | None:
    """The focus events, as (event, app), from Character Map in front to the minimized window
    restored and in front; None when either didn't come to the front. Closes Character Map."""
    before = process_ids()
    open_character_map()
    listed = eventually(
        lambda: session.ask({"cmd": "app-list"}).get("apps", []),
        lambda apps: any(
            a.get("name") == CHARACTER_MAP_NAME and a.get("pid") not in before for a in apps
        ),
    )
    other = {cast(int, a["pid"]) for a in listed if a.get("pid") not in before}
    shown = [window_of(session, pid) for pid in other]
    events: list[tuple[str, Any]] | None = None
    if any(isinstance(each, int) and to_front(each) for each in shown):
        session.ask({"cmd": "watch-focus", "on": True})
        if sys.platform == "win32":
            ctypes.WinDLL("user32").ShowWindow(ctypes.c_void_p(window), SW_RESTORE)
        if to_front(window):
            events = focus_events(session, SETTLE_SECONDS)
        session.ask({"cmd": "watch-focus", "on": False})
    for pid in other:
        os.kill(pid, signal.SIGTERM)
    eventually(lambda: running_pids(session), lambda pids: not pids & other)
    return events


def window_of(session: Asks, pid: int) -> int | None:
    """The app's front window once it shows one, or None after SETTLE_SECONDS."""
    found = eventually(
        lambda: session.ask({"cmd": "app-screenshot", "pid": pid}).get("window", {}).get("id"),
        lambda found: isinstance(found, int),
    )
    return found if isinstance(found, int) else None


def focus_events(session: Asks, seconds: float) -> list[tuple[str, Any]]:
    """The helper's focus events, as (event, app), over the next seconds, asking it nothing."""
    deadline = time.monotonic() + seconds
    events: list[tuple[str, Any]] = []
    while (left := deadline - time.monotonic()) > 0:
        try:
            line = json.loads(session.lines.get(timeout=left))
        except queue.Empty:
            break
        if str(line.get("event", "")).startswith("focus."):
            events.append((line["event"], line.get("app")))
    return events


def launch_beside_another_app(session: Asks, report: Report) -> None:
    """A launcher that exits takes only the app it opened, never one that showed meanwhile:
    Character Map started just before `calc.exe`, or a second after `rundll32.exe`, which opens
    none; nor Settings opened a second after `powercfg.exe`, which opens none though its
    description, "Power Settings Command-Line Tool", names Settings. Character Map and not
    Notepad, as Windows 11 opens Notepad in a running Notepad. Windows Server's `calc.exe` opens
    the classic "Windows Calculator", so any app but Character Map passes."""
    if session.ask({"cmd": "app-resolve", "name": CALCULATOR_NAME}).get("error") == "app_not_found":
        report.skip("a launch takes only the app its launcher opened", "Calculator isn't installed")
        return
    opened, seen = launch_beside(
        session, CALCULATOR, -0.1, open_character_map, {CHARACTER_MAP_NAME}
    )
    report.check(
        "app-resolve calc.exe, Character Map opened 0.1 s before: never Character Map",
        opened.get("ok") is not True or opened["app"].get("name") != CHARACTER_MAP_NAME,
        seen,
    )
    opened, seen = launch_beside(
        session, "rundll32.exe", 1.0, open_character_map, {CHARACTER_MAP_NAME}
    )
    report.check(
        "app-resolve rundll32.exe, which opens no app, fails with Character Map opened 1 s after",
        opened.get("ok") is not True,
        seen,
    )
    opened, seen = launch_beside(session, "powercfg.exe", 1.0, open_settings, {SETTINGS_NAME})
    report.check(
        "app-resolve powercfg.exe, whose description names Settings, never takes Settings opened"
        " 1 s after",
        opened.get("ok") is not True or opened["app"].get("name") != SETTINGS_NAME,
        seen,
    )


def open_character_map() -> None:
    subprocess.Popen([CHARACTER_MAP])


def open_settings() -> None:
    """Through the shell from this process: `explorer.exe ms-settings:` leaves an Explorer behind
    whose window can take the front."""
    if sys.platform == "win32":
        os.startfile("ms-settings:")


def launch_beside(
    session: Asks,
    launcher: str,
    other_after: float,
    open_other: Callable[[], None],
    showing: set[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The launcher's app-resolve, with the other app opened that many seconds after the request
    (before it when negative), and the apps that came up once those `showing` have; then closes
    them."""
    before = process_ids()
    other_started: float | None = None
    timer: threading.Timer | None = None
    if other_after < 0:
        other_started = time.monotonic()
        open_other()
        time.sleep(-other_after)
        began = time.monotonic()
    else:
        began = time.monotonic()

        def run_other() -> None:
            nonlocal other_started
            other_started = time.monotonic()
            open_other()

        timer = threading.Timer(other_after, run_other)
        timer.start()
    opened = session.ask({"cmd": "app-resolve", "bundle_id": launcher, "launch": True})
    took = round(time.monotonic() - began, 1)
    if timer is not None:
        timer.join(timeout=max(other_after + 1.0, 2.0))
    other_at = round(other_started - began, 2) if other_started is not None else None
    listed = eventually(
        lambda: session.ask({"cmd": "app-list"}).get("apps", []),
        lambda apps: showing <= {a.get("name") for a in apps if a.get("pid") not in before},
    )
    fresh = {cast(int, a["pid"]): a.get("name") for a in listed if a.get("pid") not in before}
    for pid in fresh:
        os.kill(pid, signal.SIGTERM)
    eventually(lambda: running_pids(session), lambda pids: not pids & fresh.keys())
    return opened, {
        "answer": opened,
        "seconds": took,
        "other_at": other_at,
        "opened": list(fresh.values()),
    }


def to_front(window: int) -> bool:
    """Brings the window to the front through the front window's input queue, as Windows lets a
    background process do, trying again until SETTLE_SECONDS pass, as Windows sometimes refuses
    one; whether it is in front."""
    if sys.platform != "win32":
        return False
    user32 = ctypes.WinDLL("user32")
    mine = ctypes.WinDLL("kernel32").GetCurrentThreadId()

    def attempt() -> bool:
        theirs = user32.GetWindowThreadProcessId(ctypes.c_void_p(foreground()), None)
        user32.AttachThreadInput(mine, theirs, True)
        user32.SetForegroundWindow(ctypes.c_void_p(window))
        user32.AttachThreadInput(mine, theirs, False)
        return foreground() == window

    return cast(bool, eventually(attempt, bool))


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


def process_ids() -> set[int]:
    """Every process running now. The apps a check opened are those that weren't, as app-list
    can't tell: it lists an app only while it shows a window, and launching Settings gives the
    shell's own Explorer one, which killed takes the taskbar away and brings it back, taking the
    front from the checks after."""
    if sys.platform != "win32":
        return set()
    ids = (ctypes.c_ulong * 16384)()
    size = ctypes.c_ulong()
    ctypes.WinDLL("kernel32").K32EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(size))
    return set(ids[: size.value // ctypes.sizeof(ctypes.c_ulong)])


def running_pids(session: Asks) -> set[int]:
    return {app.get("pid") for app in session.ask({"cmd": "app-list"}).get("apps", [])}
