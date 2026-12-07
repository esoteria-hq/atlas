"""A key the user presses in the Screen of Atlas's Chrome reaches the page as Chrome on that
computer expects it."""

from cloud_computer.page_screen_frames import ALT, CTRL, META, SHIFT, Key
from cloud_computer.page_screen_keys import chrome_key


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
