"""A key the user pressed in the Screen, as Atlas's Chrome must be told it
(docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md).

Shortcuts follow Chrome's computer, not the viewer's: Command and Control swap when the app and
Atlas's Chrome are on different kinds of computer (the app on a Mac, Atlas on a Linux server).
Chrome on a Mac takes editing shortcuts only as Blink's editor commands, since AppKit maps them
before a page sees them and a synthesized key never passes through AppKit.
"""

from dataclasses import dataclass
from typing import Literal

from cloud_computer.page_screen_frames import ALT, CTRL, META, SHIFT, Key, Keys


@dataclass(frozen=True, slots=True)
class ChromeKey:
    type: Literal["keyDown", "rawKeyDown", "keyUp"]
    key: str
    code: str
    windows_virtual_key_code: int
    modifiers: int
    text: str | None
    commands: tuple[str, ...]
    auto_repeat: bool
    location: int

    @property
    def is_keypad(self) -> bool:
        return self.location == 3


_MAC_COMMANDS: dict[tuple[int, str], str] = {
    (META, "a"): "selectAll",
    (META, "z"): "undo",
    (META | SHIFT, "z"): "redo",
    (META, "Backspace"): "deleteToBeginningOfLine",
    (META, "Delete"): "deleteToEndOfLine",
    (ALT, "Backspace"): "deleteWordBackward",
    (ALT, "Delete"): "deleteWordForward",
}
_MAC_MOVES: dict[tuple[int, str], str] = {
    (META, "ArrowLeft"): "moveToBeginningOfLine",
    (META, "ArrowRight"): "moveToEndOfLine",
    (META, "ArrowUp"): "moveToBeginningOfDocument",
    (META, "ArrowDown"): "moveToEndOfDocument",
    (ALT, "ArrowLeft"): "moveWordLeft",
    (ALT, "ArrowRight"): "moveWordRight",
}
_SWAPPED_KEYS = {
    ("Meta", "MetaLeft"): ("Control", "ControlLeft", 17),
    ("Meta", "MetaRight"): ("Control", "ControlRight", 17),
    ("Control", "ControlLeft"): ("Meta", "MetaLeft", 91),
    ("Control", "ControlRight"): ("Meta", "MetaRight", 92),
}


def pointer_modifiers(modifiers: int, *, viewer: Keys, chrome: Keys) -> int:
    """Swap Command and Control on pointer events when viewer and Chrome run on different OSes."""
    return _swapped(modifiers) if viewer != chrome else modifiers


def chrome_key(key: Key, *, viewer: Keys, chrome: Keys) -> ChromeKey:
    name, code, key_code, modifiers = key.key, key.code, key.key_code, key.modifiers
    if viewer == "pc" and _altgr(key):
        modifiers &= ~(CTRL | ALT)
    if viewer != chrome:
        modifiers = _swapped(modifiers)
        name, code, key_code = _SWAPPED_KEYS.get((name, code), (name, code, key_code))
    if key.action == "up":
        kind: Literal["keyDown", "rawKeyDown", "keyUp"] = "keyUp"
        text = None
    else:
        non_text = CTRL | META | (ALT if chrome == "pc" else 0)
        text = _text(name) if not modifiers & non_text else None
        kind = "keyDown" if text is not None else "rawKeyDown"
    return ChromeKey(
        type=kind,
        key=name,
        code=code,
        windows_virtual_key_code=key_code,
        modifiers=modifiers,
        text=text,
        commands=(
            _mac_commands(name, code, modifiers) if chrome == "mac" and kind != "keyUp" else ()
        ),
        auto_repeat=key.repeat,
        location=key.location,
    )


def _altgr(key: Key) -> bool:
    """Windows reports AltGr as Control and Alt: a character typed with both and no Windows key
    is that character, which Chrome on Linux or a Mac types only without them."""
    held = key.modifiers & (ALT | CTRL | META)
    return held == ALT | CTRL and len(key.key) == 1 and key.key.isprintable()


def _swapped(modifiers: int) -> int:
    swapped = modifiers & ~(CTRL | META)
    if modifiers & CTRL:
        swapped |= META
    if modifiers & META:
        swapped |= CTRL
    return swapped


def _text(name: str) -> str | None:
    if name == "Enter":
        return "\r"
    if len(name) == 1 or (not name.isascii() and len(name) <= 2):
        return name
    return None


def _mac_commands(name: str, code: str, modifiers: int) -> tuple[str, ...]:
    held = modifiers & (ALT | CTRL | META)
    letter = name.lower() if len(name) == 1 else name
    masked = modifiers & (ALT | CTRL | META | SHIFT)
    if command := _MAC_COMMANDS.get((masked, letter)):
        return (command,)
    if (
        code.startswith("Key")
        and len(code) == 4
        and (command := _MAC_COMMANDS.get((masked, code[3].lower())))
    ):
        return (command,)
    if move := _MAC_MOVES.get((held, name)):
        return (move + ("AndModifySelection" if modifiers & SHIFT else ""),)
    return ()
