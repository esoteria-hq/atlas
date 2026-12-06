"""A window for windows_insert.py: a rich edit whose app spends 1.5 s on its first change, as a
search-as-you-type box can, and a numbers-only edit.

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
WM_COMMAND, WM_DESTROY, WM_APP = 0x0111, 0x0002, 0x8000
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


@WNDPROC
def proc(window: int, message: int, wparam: int, lparam: int) -> int:
    if message == WM_APP:
        user.SetFocus(children[wparam])
        return 0
    if message == WM_COMMAND and wparam >> 16 == EN_CHANGE and lparam == children[0] and slow[0]:
        slow[0] = False
        time.sleep(SLOW_SECONDS)
        return 0
    if message == WM_DESTROY:
        user.PostQuitMessage(0)
        return 0
    return user.DefWindowProcW(window, message, wparam, lparam)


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
    140,
    None,
    None,
    instance,
    None,
)
for row, (control, style) in enumerate(
    [("RICHEDIT50W", ES_MULTILINE | ES_AUTOHSCROLL), ("EDIT", ES_AUTOHSCROLL | ES_NUMBER)]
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
user.SetFocus(children[0])
print(json.dumps({"window": top, "slow": children[0], "numbers": children[1]}), flush=True)
message = w.MSG()
while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
    user.TranslateMessage(ctypes.byref(message))
    user.DispatchMessageW(ctypes.byref(message))
