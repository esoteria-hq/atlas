"""What Atlas knows, by section: which of the page's files each memory line shows in (About you is
USER.md's card, Context its ## Context; Facts, How you sell and Preferences are MEMORY.md's), how
the page names a line, and Your voice's lines as it shows them."""

import hashlib
import re
from typing import Literal

from atlas.memory.layout import SELLING_LABELS, Line, Section

__all__ = ["SELLING_LABELS"]

# The page's file a line shows in. Facts keeps the wire name "business" it had as Your business.
type PageFile = Literal["about", "context", "business", "selling", "preferences"]
PAGE_FILE: dict[Section, PageFile] = {
    "name": "about",
    "what_to_call_them": "about",
    "timezone": "about",
    "notes": "about",
    "context": "context",
    "facts": "business",
    "how_you_sell": "selling",
    "preferences": "preferences",
}

# A voice line's list mark, which the page doesn't show.
_MARK = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


def page_file(line: Line) -> PageFile:
    """The page's file `line` shows in."""
    return PAGE_FILE[line.section]


def point_id(file: str, words: str) -> str:
    """How What Atlas knows names a line: its file (about, context, business, preferences, voice)
    and the first 12 hex of the sha256 of the line's words."""
    return f"{file}:{hashlib.sha256(words.encode()).hexdigest()[:12]}"


def voice_lines(text: str) -> list[str]:
    """Your voice's lines as the page shows them: blank lines and list marks gone."""
    return [line for raw in text.splitlines() if (line := voice_line(raw))]


def voice_line(raw: str) -> str:
    """A line of the voice file as the page shows it, its list mark gone."""
    return _MARK.sub("", raw).strip()


def voice_mark(raw: str) -> str:
    """A line's list mark as the file holds it ("- "), "" when it has none."""
    match = _MARK.match(raw)
    return match.group(0) if match else ""
