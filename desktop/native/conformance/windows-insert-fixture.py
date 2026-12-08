"""A window for windows_insert.py: a rich edit whose app spends 1.5 s on its first change, as a
search-as-you-type box can, a numbers-only edit, and a rich edit that hands the front to another
window of the fixture's, one with no field, the first time UI Automation asks about it, as a window
taking the front while the helper checks the field.

It prints its window handles as one JSON line, focuses child `n` on WM_APP with wParam `n`, and
quits on WM_CLOSE.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import json
import sys
import time

assert sys.platform == "win32"
SLOW_SECONDS = 1.5
WM_COMMAND, WM_DESTROY, WM_GETOBJECT, WM_APP = 0x0111, 0x0002, 0x003D, 0x8000
GWLP_WNDPROC, SW_SHOW = -4, 5
EN_CHANGE, EM_SETEVENTMASK, ENM_CHANGE = 0x0300, 0x0445, 0x0001
WS_OVERLAPPEDWINDOW, WS_VISIBLE, WS_CHILD, WS_BORDER = (
    0x00CF0000,
    0x10000000,
    0x40000000,
    0x00800000,
)
ES_MULTILINE, ES_AUTOHSCROLL, ES_NUMBER = 0x0004, 0x0080, 0x2000

user = ctypes.WinDLL("user32", use_last_error=True)
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
ctypes.WinDLL("msftedit")
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
user.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user.DefWindowProcW.restype = LRESULT
user.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user.SendMessageW.restype = LRESULT
user.CallWindowProcW.argtypes = [ctypes.c_void_p, w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user.CallWindowProcW.restype = LRESULT
user.SetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int, ctypes.c_void_p]
user.SetWindowLongPtrW.restype = ctypes.c_void_p
user.CreateWindowExW.argtypes = [
    w.DWORD,
    w.LPCWSTR,
    w.LPCWSTR,
    w.DWORD,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    w.HWND,
    w.HMENU,
    w.HINSTANCE,
    w.LPVOID,
]
user.CreateWindowExW.restype = w.HWND
kernel.GetModuleHandleW.restype = w.HMODULE


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", w.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", w.HINSTANCE),
        ("hIcon", w.HICON),
        ("hCursor", w.HANDLE),
        ("hbrBackground", w.HBRUSH),
        ("lpszMenuName", w.LPCWSTR),
        ("lpszClassName", w.LPCWSTR),
    ]


children: list[int] = []
slow = [True]
taker: list[int] = []
handing = [False]
rich_proc: list[int] = []


@WNDPROC
def proc(window: int, message: int, wparam: int, lparam: int) -> int:
    if message == WM_APP:
        user.SetFocus(children[wparam])
        handing[0] = wparam == 2
        return 0
    if message == WM_COMMAND and wparam >> 16 == EN_CHANGE and lparam == children[0] and slow[0]:
        slow[0] = False
        time.sleep(SLOW_SECONDS)
        return 0
    if message == WM_DESTROY:
        user.PostQuitMessage(0)
        return 0
    return user.DefWindowProcW(window, message, wparam, lparam)


@WNDPROC
def hands_the_front(window: int, message: int, wparam: int, lparam: int) -> int:
    if message == WM_GETOBJECT and handing[0]:
        handing[0] = False
        user.ShowWindow(taker[0], SW_SHOW)
        user.SetForegroundWindow(taker[0])
    return user.CallWindowProcW(rich_proc[0], window, message, wparam, lparam)


instance = kernel.GetModuleHandleW(None)
kind = WNDCLASSW(
    lpfnWndProc=proc, hInstance=instance, hbrBackground=6, lpszClassName="AtlasInsertFixture"
)
user.RegisterClassW(ctypes.byref(kind))
top = user.CreateWindowExW(
    0,
    "AtlasInsertFixture",
    "Atlas insert fixture",
    WS_OVERLAPPEDWINDOW | WS_VISIBLE,
    120,
    120,
    700,
    185,
    None,
    None,
    instance,
    None,
)
for row, (control, style) in enumerate(
    [
        ("RICHEDIT50W", ES_MULTILINE | ES_AUTOHSCROLL),
        ("EDIT", ES_AUTOHSCROLL | ES_NUMBER),
        ("RICHEDIT50W", ES_MULTILINE | ES_AUTOHSCROLL),
    ]
):
    child = user.CreateWindowExW(
        0,
        control,
        "",
        WS_CHILD | WS_VISIBLE | WS_BORDER | style,
        10,
        10 + 45 * row,
        660,
        34,
        top,
        row + 100,
        instance,
        None,
    )
    children.append(child)
user.SendMessageW(children[0], EM_SETEVENTMASK, 0, ENM_CHANGE)
rich_proc.append(
    user.SetWindowLongPtrW(children[2], GWLP_WNDPROC, ctypes.cast(hands_the_front, ctypes.c_void_p))
)
taker.append(
    user.CreateWindowExW(
        0,
        "AtlasInsertFixture",
        "Atlas insert fixture: another window",
        WS_OVERLAPPEDWINDOW,
        160,
        360,
        400,
        120,
        None,
        None,
        instance,
        None,
    )
)
user.SetFocus(children[0])
print(
    json.dumps(
        {
            "window": top,
            "slow": children[0],
            "numbers": children[1],
            "moving": children[2],
            "other": taker[0],
        }
    ),
    flush=True,
)
message = w.MSG()
while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
    user.TranslateMessage(ctypes.byref(message))
    user.DispatchMessageW(ctypes.byref(message))
