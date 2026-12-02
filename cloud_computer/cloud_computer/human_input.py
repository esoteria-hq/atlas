"""Typing and pointing at a person's pace: sites that watch how a page is used (LinkedIn, Sales
Navigator, CRMs) wall off text that lands whole and clicks that come from nowhere. Grok Bot
"types one character at a time and moves the mouse on every website it fills in" (changelog
v0.78.1; `mcp/playwright-human-input.ts`), and Atlas does the same
(docs/adr/2026-11-09-the-cloud-browser-keeps-the-clock-of-where-it-browses-from.md, which cites
Grok Bot's files and lines).

Each key is held 60-100 ms with 30-70 ms between keys, both scaled down so one field never
takes over 9 s: Grok Bot's `KEYSTROKE_HOLD_MS`, `KEYSTROKE_GAP_MS` and
`KEYSTROKE_TYPING_BUDGET_MS`. A page slow to take keys makes typing slower than its pace, so the
9 s are kept by the clock: once passed, the rest is inserted at once. A key on a US keyboard
goes as Chrome input (down with its character, up); any other character, as Playwright's
`keyboard.type` sends one, is inserted as text, and so is a line break, which is never an Enter
that could send the page first. The caller's check runs every few keys and before each space,
and stops typing when the focus left the field or the user took over.

The pointer glides to where it presses along a slight curve, faster in the middle, in 8 to 24
moves 8-18 ms apart (more moves for a longer way), from where the last press on that page left
it, every move on the part of the page that is seen, where the page hears it. Grok Bot's own
curve isn't in its shipped files (only its drag's 12 even steps), so these numbers are Atlas's.
"""

import asyncio
import math
import random
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

Pause = tuple[float, float]


@dataclass(frozen=True)
class KeyPace:
    """Seconds a key is held and between keys, and the most one field's typing may take."""

    hold: Pause = (0.060, 0.100)
    gap: Pause = (0.030, 0.070)
    budget: float = 9.0

    def for_text(self, characters: int) -> "KeyPace":
        """The pace for `characters` keys: as it is, or slower ends scaled so the longest
        typing fits the budget (`keystrokePacing`)."""
        longest = characters * (self.hold[1] + self.gap[1])
        if longest <= self.budget:
            return self
        scale = self.budget / longest
        return KeyPace(
            (self.hold[0] * scale, self.hold[1] * scale),
            (self.gap[0] * scale, self.gap[1] * scale),
            self.budget,
        )


# A US keyboard: each character's key and code, Windows key number, and whether Shift is held.
_ROW = "`1234567890-=[]\\;',./"
_ROW_SHIFTED = '~!@#$%^&*()_+{}|:"<>?'
_ROW_CODES = (
    ("Backquote", 192),
    *((f"Digit{digit}", 48 + digit) for digit in (1, 2, 3, 4, 5, 6, 7, 8, 9, 0)),
    ("Minus", 189),
    ("Equal", 187),
    ("BracketLeft", 219),
    ("BracketRight", 221),
    ("Backslash", 220),
    ("Semicolon", 186),
    ("Quote", 222),
    ("Comma", 188),
    ("Period", 190),
    ("Slash", 191),
)
_SHIFT = 8


@dataclass(frozen=True)
class Key:
    key: str
    code: str
    number: int
    shift: bool = False


def us_key(character: str) -> Key | None:
    """The US keyboard's key for `character`; None for one it has no key for."""
    if character == " ":
        return Key(" ", "Space", 32)
    if character.isascii() and character.isalpha():
        return Key(
            character, f"Key{character.upper()}", ord(character.upper()), character.isupper()
        )
    for row, shift in ((_ROW, False), (_ROW_SHIFTED, True)):
        if (column := row.find(character)) >= 0:
            code, number = _ROW_CODES[column]
            return Key(character, code, number, shift)
    return None


Send = Callable[[str, dict[str, Any]], Awaitable[object]]
Sleep = Callable[[float], Awaitable[None]]
# Raises to stop typing where it is; given how many characters went in so far.
Still = Callable[[int], Awaitable[None]]


async def _always(_typed: int) -> None:
    return None


# Keys typed between two checks that the field still holds the focus. A space is always checked
# first: on a focused button or checkbox it presses it.
CHECK_EVERY = 4


async def type_text(
    send: Send,
    text: str,
    *,
    pace: KeyPace | None = None,
    rand: random.Random | None = None,
    sleep: Sleep = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
    still: Still = _always,
) -> None:
    """Type `text` into what holds the focus, one character at a time, by `send(method, params)`
    on its page's Chrome protocol session. `still` runs before the first key, every
    `CHECK_EVERY` keys and before each space, and raises to stop typing there. Once the pace's
    budget has passed by `clock` (a page slow to take each key makes typing slower than its
    pace), the rest goes in as one insert, so a long note never outlasts its action."""
    pace = (pace or KeyPace()).for_text(len(text))
    rand = rand or random.Random()
    ends = clock() + pace.budget
    unchecked = CHECK_EVERY
    for number, character in enumerate(text):
        if number:
            await sleep(rand.uniform(*pace.gap))
        late = clock() >= ends
        if late or unchecked >= CHECK_EVERY or character == " ":
            await still(number)
            unchecked = 0
        if late:
            await send("Input.insertText", {"text": text[number:]})
            return
        unchecked += 1
        key = us_key(character)
        if key is None:
            await send("Input.insertText", {"text": character})
            continue
        pressed = {
            "key": key.key,
            "code": key.code,
            "windowsVirtualKeyCode": key.number,
            "modifiers": _SHIFT if key.shift else 0,
        }
        await send(
            "Input.dispatchKeyEvent",
            {"type": "keyDown", "text": character, "unmodifiedText": character, **pressed},
        )
        await sleep(rand.uniform(*pace.hold))
        await send("Input.dispatchKeyEvent", {"type": "keyUp", **pressed})


async def erase(send: Send) -> None:
    """Press Backspace once, as a person empties a field whose text they selected."""
    pressed = {"key": "Backspace", "code": "Backspace", "windowsVirtualKeyCode": 8}
    await send("Input.dispatchKeyEvent", {"type": "rawKeyDown", **pressed})
    await send("Input.dispatchKeyEvent", {"type": "keyUp", **pressed})


Point = tuple[float, float]
# The width and height of the part of a page that is seen, in CSS pixels. Chrome sends the page no
# pointer event for a point outside it, so a site never sees a move made there.
Size = tuple[float, float]


def _on(seen: Size, point: Point) -> Point:
    return (min(max(point[0], 0.0), seen[0] - 1), min(max(point[1], 0.0), seen[1] - 1))


def glide(start: Point, end: Point, seen: Size, rand: random.Random | None = None) -> list[Point]:
    """The points a hand passes moving the pointer from `start` to `end`: a gentle curve to one
    side, eased in and out, ending exactly on `end`. Every point is on the part of the page
    `seen` shows: the start and the curve's pull are kept there, and the curve never leaves the
    triangle they make with `end`."""
    rand = rand or random.Random()
    (x0, y0), (x1, y1) = _on(seen, start), end
    distance = math.hypot(x1 - x0, y1 - y0)
    steps = max(8, min(24, round(distance / 40)))
    # The curve's pull, to one side of the straight line, at most a fifth of the way across.
    bend = rand.uniform(-0.2, 0.2) * distance
    cx, cy = _on(
        seen,
        (
            (x0 + x1) / 2 + (-(y1 - y0) / distance * bend if distance else 0.0),
            (y0 + y1) / 2 + ((x1 - x0) / distance * bend if distance else 0.0),
        ),
    )
    points: list[Point] = []
    for step in range(1, steps + 1):
        t = step / steps
        t = t * t * (3 - 2 * t)
        x = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t**2 * x1
        y = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t**2 * y1
        points.append((round(x, 1), round(y, 1)))
    points[-1] = end
    return points


# Seconds between two moves of a glide (8 to 24 moves, by the way's length).
GLIDE_STEP: Pause = (0.008, 0.018)
# Where the pointer was last pressed on each page (by its protocol session), so the next glide
# starts there; a page it hasn't been on yet starts it a short way from the target.
_RESTING: "OrderedDict[str, Point]" = OrderedDict()
_REMEMBERED = 64


def resting_on(page: str, target: Point, rand: random.Random | None = None) -> Point:
    """Where the pointer is on `page`: where it last went, or a plausible spot near `target`."""
    if (found := _RESTING.get(page)) is not None:
        return found
    rand = rand or random.Random()
    angle, reach = rand.uniform(0, 2 * math.pi), rand.uniform(150, 400)
    return (target[0] + math.cos(angle) * reach, target[1] + math.sin(angle) * reach)


def rests_at(page: str, point: Point) -> None:
    _RESTING[page] = point
    _RESTING.move_to_end(page)
    while len(_RESTING) > _REMEMBERED:
        _RESTING.popitem(last=False)
