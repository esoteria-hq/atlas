"""A key the user presses in the Screen of Atlas's Chrome reaches the page as Chrome on that
computer expects it."""

import json
from pathlib import Path

from cloud_computer.page_screen_frames import (
    ALT,
    CTRL,
    META,
    SHIFT,
    Key,
    Keys,
    decode_from_viewer,
)
from cloud_computer.page_screen_keys import ChromeKey, chrome_key, pointer_modifiers


def down(key: str, code: str, key_code: int, modifiers: int = 0) -> Key:
    return Key("down", key, code, key_code, modifiers, repeat=False, location=0)


def test_command_a_selects_all_on_a_mac_chrome() -> None:
    pressed = chrome_key(down("a", "KeyA", 65, META), viewer="mac", chrome="mac")

    assert pressed.type == "rawKeyDown"
    assert pressed.modifiers == META
    assert pressed.text is None
    assert pressed.commands == ("selectAll",)


def test_command_becomes_control_for_a_chrome_on_linux() -> None:
    pressed = chrome_key(down("a", "KeyA", 65, META), viewer="mac", chrome="pc")

    assert pressed.type == "rawKeyDown"
    assert pressed.modifiers == CTRL
    assert pressed.commands == ()


def test_control_becomes_command_for_a_pc_viewer_of_a_mac_chrome() -> None:
    pressed = chrome_key(down("z", "KeyZ", 90, CTRL | SHIFT), viewer="pc", chrome="mac")

    assert pressed.modifiers == META | SHIFT
    assert pressed.commands == ("redo",)


def test_the_command_key_itself_becomes_control_across_computers() -> None:
    pressed = chrome_key(down("Meta", "MetaLeft", 91, META), viewer="mac", chrome="pc")

    assert (pressed.key, pressed.code, pressed.windows_virtual_key_code) == (
        "Control",
        "ControlLeft",
        17,
    )
    assert pressed.modifiers == CTRL


def test_a_printable_key_carries_its_text_and_enter_submits() -> None:
    letter = chrome_key(down("A", "KeyA", 65, SHIFT), viewer="pc", chrome="pc")
    enter = chrome_key(down("Enter", "Enter", 13), viewer="pc", chrome="pc")
    arrow = chrome_key(down("ArrowLeft", "ArrowLeft", 37), viewer="pc", chrome="pc")
    released = chrome_key(
        Key("up", "A", "KeyA", 65, SHIFT, repeat=False, location=0), viewer="pc", chrome="pc"
    )

    assert (letter.type, letter.text) == ("keyDown", "A")
    assert (enter.type, enter.text) == ("keyDown", "\r")
    assert (arrow.type, arrow.text) == ("rawKeyDown", None)
    assert (released.type, released.text) == ("keyUp", None)


def test_mac_line_and_word_moves_and_deletes_are_editor_commands() -> None:
    def commands(key: str, code: str, key_code: int, modifiers: int) -> tuple[str, ...]:
        return chrome_key(down(key, code, key_code, modifiers), viewer="mac", chrome="mac").commands

    assert commands("ArrowLeft", "ArrowLeft", 37, META) == ("moveToBeginningOfLine",)
    assert commands("ArrowRight", "ArrowRight", 39, META | SHIFT) == (
        "moveToEndOfLineAndModifySelection",
    )
    assert commands("Backspace", "Backspace", 8, ALT) == ("deleteWordBackward",)
    assert commands("ArrowLeft", "ArrowLeft", 37, ALT) == ("moveWordLeft",)
    assert commands("ArrowLeft", "ArrowLeft", 37, 0) == ()


def test_a_held_key_repeats_and_a_keypad_key_says_so() -> None:
    held = chrome_key(
        Key("down", "1", "Numpad1", 97, 0, repeat=True, location=3), viewer="pc", chrome="pc"
    )

    assert held.auto_repeat
    assert held.location == 3
    assert held.is_keypad


def test_altgr_from_a_pc_viewer_types_its_character_on_any_chrome() -> None:
    def altgr(key: str, code: str, key_code: int, chrome: Keys) -> ChromeKey:
        return chrome_key(down(key, code, key_code, CTRL | ALT), viewer="pc", chrome=chrome)

    [sent] = [
        bytes.fromhex(example["hex"])
        for example in json.loads((Path(__file__).parent / "page_screen_frames.json").read_text())[
            "messages"
        ]
        if example["name"] == "AltGr-Q on a German Windows keyboard"
    ]
    pressed = decode_from_viewer(sent)
    assert isinstance(pressed, Key)
    at_sign = chrome_key(pressed, viewer="pc", chrome="pc")
    euro = altgr("€", "KeyE", 69, "pc")
    ogonek = altgr("ą", "KeyA", 65, "mac")
    shortcut = altgr("Delete", "Delete", 46, "pc")

    assert (at_sign.type, at_sign.text, at_sign.modifiers) == ("keyDown", "@", 0)
    assert (euro.text, euro.modifiers) == ("€", 0)
    assert (ogonek.text, ogonek.modifiers, ogonek.commands) == ("ą", 0, ())
    assert (shortcut.type, shortcut.text, shortcut.modifiers) == ("rawKeyDown", None, CTRL | ALT)


def test_control_option_on_a_mac_viewer_stays_a_shortcut() -> None:
    pressed = chrome_key(down("q", "KeyQ", 81, CTRL | ALT), viewer="mac", chrome="mac")

    assert (pressed.type, pressed.text) == ("rawKeyDown", None)


def test_pointer_modifiers_swap_command_and_control_across_platforms() -> None:
    assert pointer_modifiers(META | SHIFT, viewer="mac", chrome="pc") == CTRL | SHIFT
    assert pointer_modifiers(CTRL, viewer="pc", chrome="mac") == META
    assert pointer_modifiers(META, viewer="mac", chrome="mac") == META


def test_alt_letter_on_pc_sends_no_stray_text_and_non_latin_mac_command_uses_code() -> None:
    alt_f = chrome_key(down("f", "KeyF", 70, ALT), viewer="pc", chrome="pc")
    cyrillic_a = chrome_key(down("ф", "KeyA", 65, META), viewer="mac", chrome="mac")

    assert (alt_f.type, alt_f.text) == ("rawKeyDown", None)
    assert cyrillic_a.commands == ("selectAll",)
