"""Hermes's `§`-separated USER.md and MEMORY.md placed in sections, every line kept: USER.md's
plain entries become Notes or Context (its "Name:", "What to call them:" and "Timezone:" entries
their fields), its "Prefers:" entries MEMORY.md's Preferences, its How you sell answers MEMORY.md's
How you sell, and MEMORY.md's entries its Facts. The store applies it under its locks and logs each
line moved."""

import re
from dataclasses import dataclass

from atlas.memory.layout import (
    RETIRED_PREFERS,
    RULES,
    Line,
    Section,
    Target,
    labelled,
    selling_key,
)

OLD_DELIMITER = "\n§\n"
# An entry about what the user is after or steers clear of reads as Context, not a Note.
_CONTEXT_WORDS = re.compile(
    r"\b(working on|works on|focus|focused|cares?|caring|priorit\w*|goals?|avoids?|avoid|"
    r"worried|wants?|trying|plans?|this (?:week|month|quarter|year)|currently|project)\b",
    re.IGNORECASE,
)
_LABEL = re.compile(r"^\s*([^:\n]{1,40}?)\s*:\s*(.+)$", re.DOTALL)
_MARK = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


@dataclass(frozen=True)
class Placed:
    """An old entry's line in the layout: the line, and the entry it came from."""

    line: Line
    was: str


def old_entries(raw: str) -> list[str]:
    """The entries of a Hermes file, stripped and without repeats."""
    entries = (part.strip() for part in raw.replace("\r\n", "\n").split(OLD_DELIMITER))
    return list(dict.fromkeys(entry for entry in entries if entry))


def placed(target: Target, raw: str) -> list[Placed]:
    """Every line of an old file's entries where the layout keeps it; an entry over several lines
    becomes one line each, its list marks gone. A second answer to a single field or a How you
    sell field goes to Notes or Facts, as it reads."""
    out: list[Placed] = []
    taken: set[str] = set()
    for entry in old_entries(raw):
        for words in _one_per_line(entry):
            line = _line_of(target, words)
            key = _single_key(line)
            if key is not None and key in taken:
                line = Line("notes" if line.target == "user" else "facts", words)
            elif key is not None:
                taken.add(key)
            out.append(Placed(line, entry))
    return out


def _line_of(target: Target, words: str) -> Line:
    if target == "memory":
        return Line("facts", words)
    match = _LABEL.match(words)
    label = match.group(1).strip().casefold() if match else None
    if match and label == RETIRED_PREFERS.casefold():
        value = match.group(2).strip()
        return Line("preferences", value[:1].upper() + value[1:])
    if selling_key(words) is not None:
        return Line("how_you_sell", words)
    for section in ("name", "what_to_call_them", "timezone"):
        rule = RULES[section]
        if label == rule.title.casefold():
            made = labelled(rule, words)
            if isinstance(made, Line):
                return made
    section: Section = "context" if _CONTEXT_WORDS.search(words) else "notes"
    return Line(section, words)


def _single_key(line: Line) -> str | None:
    if RULES[line.section].single:
        return line.section
    if line.section == "how_you_sell":
        return f"selling:{selling_key(line.text)}"
    return None


def _one_per_line(entry: str) -> list[str]:
    return [words for raw in entry.splitlines() if (words := _MARK.sub("", raw).strip())]
