"""`insert-text` into Windows 11 Notepad, in front, as dictation types there (../contract.md).

It opens a file of its own in Notepad, brings that window to the front, types one long line of
mixed scripts and reads the document back through `app-state`. It takes the front from whoever
runs it, so it runs only in CI (`CI` set), as `paste` does. Notepad already open means windows
this must not close, so the check says so and skips. Notepad reopens the tabs it held when it
last closed, so the case touches only a window titled with its own file, saves and closes that
tab before it quits Notepad, and never edits another tab.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from mac_app_driving import Report, find
from windows_app_launch import NOTEPAD

LINE = "The quick brown fox jumps over 13 lazy dogs — Ünïcødé 東京 🙂"
OPENS_SECONDS = 60.0
FRONT_SECONDS = 10.0
SETTLE_SECONDS = 5.0
CONTROL, SHIFT = 0x11, 0x10


def checks(session: Any, report: Report) -> None:
    """Types LINE into a Notepad of its own and reads it back."""
    name = "insert-text types a long mixed line into Notepad exactly"
    if not os.environ.get("CI"):
        report.skip(name, "it takes the front, so it runs only in CI (CI set)")
        return
    if notepad_pid(session) is not None:
        report.skip(name, "Notepad is already open")
        return
    with tempfile.TemporaryDirectory(prefix="atlas-insert-", ignore_cleanup_errors=True) as folder:
        page = Path(folder) / "insert-text.txt"
        page.write_bytes(b"")
        subprocess.Popen([NOTEPAD, str(page)])
        pid = opened(session, page.name)
        if pid is None:
            report.check("Notepad opens the case's own file", False)
            return
        try:
            typed_into(session, report, pid, page.name, name)
        finally:
            close_tab(session, pid, page.name)
            # Notepad wasn't running before, so every Notepad process is one this opened.
            for _ in range(10):
                left = notepad_pid(session)
                if left is None:
                    break
                with contextlib.suppress(OSError):
                    os.kill(left, signal.SIGTERM)
                time.sleep(0.5)


def typed_into(session: Any, report: Report, pid: int, title: str, name: str) -> None:
    front = bring_forward(session, pid, title)
    if not report.check("Notepad comes to the front with the case's file", front, front):
        return
    before = page_value(session, pid, title)
    if not report.check("the case's file starts empty", before == "", {"value": before}):
        return
    typed = session.ask({"cmd": "insert-text", "text": LINE})
    value = settled(lambda: page_value(session, pid, title))
    # Escaped, as a Windows console's code page can't print every character of LINE.
    if not report.check(name, typed == {"ok": True} and value == LINE, {"reply": typed}):
        print(f"      read back: {ascii(value)}")


def notepad_pid(session: Any) -> int | None:
    for app in session.ask({"cmd": "app-list"}).get("apps", []):
        if str(app.get("bundle_id", "")).lower() == NOTEPAD:
            return int(app["pid"])
    return None


def ours(session: Any, pid: int, title: str) -> dict[str, Any] | None:
    """The app-state of the Notepad window showing the case's file, else None. Notepad can reopen
    several windows, and app-state alone reads its frontmost."""
    assert sys.platform == "win32"
    user = ctypes.WinDLL("user32")
    found: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(window: int, _: int) -> bool:
        owner = ctypes.c_ulong()
        user.GetWindowThreadProcessId(ctypes.c_void_p(window), ctypes.byref(owner))
        text = ctypes.create_unicode_buffer(512)
        user.GetWindowTextW(ctypes.c_void_p(window), text, 512)
        if owner.value == pid and text.value.lstrip("*").startswith(f"{title} - "):
            found.append(window)
        return True

    user.EnumWindows(each, None)
    if not found:
        return None
    state = session.ask({"cmd": "app-state", "pid": pid, "window": found[0]})
    return state if state.get("ok") is True else None


def opened(session: Any, title: str) -> int | None:
    deadline = time.monotonic() + OPENS_SECONDS
    while time.monotonic() < deadline:
        pid = notepad_pid(session)
        if pid is not None and ours(session, pid, title):
            return pid
        time.sleep(0.5)
    return None


def bring_forward(session: Any, pid: int, title: str) -> bool:
    """Windows lets the process that sent the last input event take the foreground: a Shift press
    and release is that event."""
    assert sys.platform == "win32"
    user = ctypes.WinDLL("user32")
    deadline = time.monotonic() + FRONT_SECONDS
    while time.monotonic() < deadline:
        state = ours(session, pid, title)
        if state is None:
            return False
        if in_front(state):
            return True
        user.keybd_event(SHIFT, 0, 0, 0)
        user.keybd_event(SHIFT, 0, 2, 0)
        user.SetForegroundWindow(ctypes.c_void_p(state["window"]["id"]))
        time.sleep(0.5)
    return False


def in_front(state: dict[str, Any]) -> bool:
    assert sys.platform == "win32"
    user = ctypes.WinDLL("user32")
    user.GetForegroundWindow.restype = ctypes.c_void_p
    return user.GetForegroundWindow() == state["window"]["id"]


def page_value(session: Any, pid: int, title: str) -> Any:
    state = ours(session, pid, title)
    page = find(state, "Document") if state else {}
    # app-state leaves out an empty value.
    return page.get("value", "") if page else None


def close_tab(session: Any, pid: int, title: str) -> None:
    """Saves and closes the case's tab, so Notepad doesn't reopen it, while Notepad shows it in
    front; otherwise leaves the keys unsent."""
    assert sys.platform == "win32"
    user = ctypes.WinDLL("user32")
    for letter in "SW":
        state = ours(session, pid, title)
        if state is None or not in_front(state):
            return
        user.keybd_event(CONTROL, 0, 0, 0)
        user.keybd_event(ord(letter), 0, 0, 0)
        user.keybd_event(ord(letter), 0, 2, 0)
        user.keybd_event(CONTROL, 0, 2, 0)
        time.sleep(1.0)


def settled(read: Any) -> Any:
    """The value once it is LINE, else once it has stopped changing for a second."""
    deadline = time.monotonic() + SETTLE_SECONDS
    last, since = read(), time.monotonic()
    while time.monotonic() < deadline and last != LINE:
        time.sleep(0.2)
        now = read()
        if now != last:
            last, since = now, time.monotonic()
        elif time.monotonic() - since >= 1.0:
            break
    return last
