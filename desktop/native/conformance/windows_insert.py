"""`insert-text` into windows in front, as dictation types there (../contract.md).

It types one long line of mixed scripts into the fields of windows-insert-fixture.py and of a
Notepad file of its own, and reads each back. The fixture's rich edit is slow to take the change,
and the line must still go in once with `ok`, since any other answer makes the app paste it again;
its numbers-only box must take only the digits, as typing gives. Its third field hands the front to
another window while the helper checks it, so the line must go nowhere, with `target_changed`.
Notepad's document is read back from its control in focus: Windows 11's rich edit, or on Windows
Server (CI's runner) the classic edit, which still gets key events. It takes the front from whoever
runs it, so it runs only in CI (`CI` set), as `paste` does. Notepad already open means windows this
must not close, so the Notepad check says so and skips. Notepad reopens the tabs it held when it
last closed, so the case touches only a window titled with its own file, saves and closes that tab
before it quits Notepad, and never edits another tab.
"""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import IO, Any, cast

from mac_app_driving import Report
from windows_app_launch import NOTEPAD

LINE = "The quick brown fox jumps over 13 lazy dogs — Ünïcødé 東京 🙂"
FIXTURE = Path(__file__).resolve().parent / "windows-insert-fixture.py"
OPENS_SECONDS = 60.0
FRONT_SECONDS = 10.0
SETTLE_SECONDS = 5.0
CONTROL, SHIFT = 0x11, 0x10
WM_CLOSE, WM_GETTEXT, WM_GETTEXTLENGTH, WM_APP = 0x0010, 0x000D, 0x000E, 0x8000


def checks(session: Any, report: Report) -> None:
    """Types LINE into the fixture's fields and a Notepad of its own and reads each back."""
    if not os.environ.get("CI"):
        report.skip("insert-text", "it takes the front, so it runs only in CI (CI set)")
        return
    into_fixture(session, report)
    name = "insert-text types a long mixed line into Notepad exactly"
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


def into_fixture(session: Any, report: Report) -> None:
    assert sys.platform == "win32"
    user = ctypes.WinDLL("user32")
    fixture = subprocess.Popen([sys.executable, str(FIXTURE)], stdout=subprocess.PIPE, text=True)
    handles: dict[str, int] = json.loads(cast(IO[str], fixture.stdout).readline() or "{}")
    ok = {"ok": True}
    cases = [
        (
            0,
            "slow",
            LINE,
            ok,
            "insert-text into a field slow to take the change answers ok, the line in once",
        ),
        (
            1,
            "numbers",
            "13",
            ok,
            "insert-text into a numbers-only box gives it only the digits, as typing does",
        ),
        (
            2,
            "moving",
            "",
            {"ok": False, "error": "target_changed"},
            "insert-text refuses when another window takes the front while it checks the field",
        ),
    ]
    try:
        if not report.check("the insert fixture opens", "window" in handles, handles):
            return
        window = handles["window"]
        for index, field, wanted, answer, name in cases:
            if not report.check(
                f"the insert fixture comes to the front ({field})", to_front(window)
            ):
                return
            user.SendMessageW(ctypes.c_void_p(window), WM_APP, index, 0)
            typed = session.ask({"cmd": "insert-text", "text": LINE})
            value = settled(lambda field=field: text_of(handles[field]))
            report.check(
                name,
                typed == answer and value == wanted,
                {"reply": typed, "value": ascii(value)},
            )
    finally:
        if "window" in handles:
            user.PostMessageW(ctypes.c_void_p(handles["window"]), WM_CLOSE, 0, 0)
        try:
            fixture.wait(timeout=10)
        except subprocess.TimeoutExpired:
            fixture.kill()


def text_of(control: int) -> str | None:
    assert sys.platform == "win32"
    user = ctypes.WinDLL("user32")
    user.SendMessageTimeoutW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    length = ctypes.c_size_t()
    if not user.SendMessageTimeoutW(
        control, WM_GETTEXTLENGTH, 0, None, 0, 5000, ctypes.byref(length)
    ):
        return None
    text = ctypes.create_unicode_buffer(length.value + 2)
    if not user.SendMessageTimeoutW(
        control, WM_GETTEXT, length.value + 2, ctypes.addressof(text), 0, 5000, ctypes.byref(length)
    ):
        return None
    return text.value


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
    state = ours(session, pid, title)
    return state is not None and to_front(state["window"]["id"])


def to_front(window: int) -> bool:
    """Windows lets the process that sent the last input event take the foreground: a Shift press
    and release is that event."""
    assert sys.platform == "win32"
    user = ctypes.WinDLL("user32")
    user.GetForegroundWindow.restype = ctypes.c_void_p
    deadline = time.monotonic() + FRONT_SECONDS
    while time.monotonic() < deadline:
        if user.GetForegroundWindow() == window:
            return True
        user.keybd_event(SHIFT, 0, 0, 0)
        user.keybd_event(SHIFT, 0, 2, 0)
        user.SetForegroundWindow(ctypes.c_void_p(window))
        time.sleep(0.5)
    return False


def in_front(state: dict[str, Any]) -> bool:
    assert sys.platform == "win32"
    user = ctypes.WinDLL("user32")
    user.GetForegroundWindow.restype = ctypes.c_void_p
    return user.GetForegroundWindow() == state["window"]["id"]


def page_value(session: Any, pid: int, title: str) -> str | None:
    """The text of the control in focus in the case's window. UI Automation gives no value for the
    classic Notepad's multi-line edit (Windows Server's, on CI's runner), so it's read as a window's
    text, which Windows 11 Notepad's rich edit gives too."""
    state = ours(session, pid, title)
    focus = focused(state["window"]["id"]) if state else None
    return text_of(focus) if focus else None


def focused(window: int) -> int | None:
    assert sys.platform == "win32"
    user = ctypes.WinDLL("user32")

    class GuiThreadInfo(ctypes.Structure):
        _fields_ = [
            ("cbSize", ctypes.c_ulong),
            ("flags", ctypes.c_ulong),
            ("hwndActive", ctypes.c_void_p),
            ("hwndFocus", ctypes.c_void_p),
            ("hwndCapture", ctypes.c_void_p),
            ("hwndMenuOwner", ctypes.c_void_p),
            ("hwndMoveSize", ctypes.c_void_p),
            ("hwndCaret", ctypes.c_void_p),
            ("rcCaret", ctypes.c_long * 4),
        ]

    info = GuiThreadInfo(cbSize=ctypes.sizeof(GuiThreadInfo))
    thread = user.GetWindowThreadProcessId(ctypes.c_void_p(window), None)
    if not thread or not user.GetGUIThreadInfo(thread, ctypes.byref(info)):
        return None
    return info.hwndFocus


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
    """The value once it has stopped changing for a second. Not sooner, even when it already reads
    right: typed keys still arriving would land in the next case's field, and a second line in."""
    deadline = time.monotonic() + SETTLE_SECONDS
    last, since = read(), time.monotonic()
    while time.monotonic() < deadline:
        time.sleep(0.2)
        now = read()
        if now != last:
            last, since = now, time.monotonic()
        elif time.monotonic() - since >= 1.0:
            break
    return last
