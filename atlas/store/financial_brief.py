"""What a money check reads first about the work behind its card. A context within BRIEF_CHARS
is given whole, as it always was. A longer one is cut to fit: its sources share what the rest
of it leaves, the newest of each kind the most, and a source within its share is given whole. A
cut source shows its start, the lines of its cut middle that name money, and its end, and says
where the whole of it is saved in the check's session and from which line to read on, for Read
and SearchFiles. Grok Bot's approval reviewer reads a capped slice the same way
(sand-eval-runner.cjs:545051-545056). The whole context stays the evidence the check's quotes
are checked against (`financial_evidence.remember`)."""

import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from atlas.source_refs import SourceRef, capture_sources, read_sources
from atlas.store import saved_results
from atlas.store.financial_evidence import readable
from atlas.store.task_sources import lines_within

logger = logging.getLogger(__name__)

# The most of the context the check first reads. Live 2026-11-05..10 the context was ~80K
# characters typically and 533K at most; one within this costs what it did before.
BRIEF_CHARS = 40_000
# A cut source's heading and the line saying where it is saved, and the least it shows.
_POINTER_CHARS = 400
_LEAST_CHARS = 1_500
# A cut source's end, and how far a money line reaches either side of its figure.
_END_CHARS = 1_000
_AROUND = 160
# A figure with a currency sign, code or word: a cut source's money lines.
_MONEY = re.compile(
    r"[$€£¥₹]\s?\d"
    r"|\d(?:[\d,.]*\d)?\s?(?:k|m|bn)?\s?(?:USD|EUR|GBP|JPY|INR|CAD|AUD|dollars?|euros?|pounds?"
    r"|rupees?)\b"
    r"|\b(?:USD|EUR|GBP|JPY|INR|CAD|AUD)\s?\d",
    re.IGNORECASE,
)
# The context's parts read as sources, each under its own heading.
_SOURCES = {
    "source_material": "What the work behind the card read, newest first",
    "follow_through": "Its Open item as it changed, newest first",
}


@dataclass(frozen=True)
class _Source:
    kind: str
    heading: str
    text: str
    references: tuple[SourceRef, ...]
    weight: float


def brief(
    context: dict[str, Any], references: tuple[SourceRef, ...], session: str, now: float
) -> str:
    """`context` (`financial.context` without its card) as the check first reads it, its cut
    sources saved under `session` with the sources they came from; `references` are the whole
    context's, which an Open item's snapshot carries."""
    whole = readable(context)
    if len(whole) <= BRIEF_CHARS:
        return whole
    rest = readable({key: value for key, value in context.items() if key not in _SOURCES})
    sources = list(_sources(context, references))
    room = BRIEF_CHARS - len(rest) - _POINTER_CHARS * (len(sources) + len(_SOURCES))
    shares = _shares([len(source.text) for source in sources], [s.weight for s in sources], room)
    parts = [rest]
    for kind, heading in _SOURCES.items():
        mine = [(s, share) for s, share in zip(sources, shares, strict=True) if s.kind == kind]
        if not mine:
            continue
        parts.append(
            f'\n{heading} (also source "context"). Each is whole when it fits; a cut one shows'
            " its start, the lines further on that name money, and its end, and says where the"
            " whole of it is saved."
        )
        parts.extend(_shown(source, share, session, now) for source, share in mine)
    return "\n".join(parts)


def _sources(context: dict[str, Any], references: tuple[SourceRef, ...]) -> Iterator[_Source]:
    for number, item in enumerate(context.get("source_material") or [], start=1):
        yield _Source(
            "source_material",
            f"[{number}] {item.get('label') or 'A read'}",
            readable(item.get("content")),
            read_sources(item.get("sources")),
            1 / number,
        )
    for number, item in enumerate(context.get("follow_through") or [], start=1):
        heading = f"[{number}] Open item at {item.get('at')}"
        yield _Source("follow_through", heading, readable(item), references, 1 / number)


def _shares(sizes: list[int], weights: list[float], room: int) -> list[int]:
    """Each source's characters of `room`, by weight: one within its share is whole, and what it
    leaves goes to the others."""
    shares = [0] * len(sizes)
    left, waiting = room, set(range(len(sizes)))
    while waiting:
        weight = sum(weights[i] for i in waiting)
        whole = {i for i in waiting if sizes[i] <= max(left, 0) * weights[i] / weight}
        if not whole:
            for i in waiting:
                shares[i] = max(_LEAST_CHARS, int(max(left, 0) * weights[i] / weight))
            break
        for i in whole:
            shares[i], left = sizes[i], left - sizes[i]
        waiting -= whole
    return shares


def _shown(source: _Source, share: int, session: str, now: float) -> str:
    if len(source.text) <= share:
        return f"{source.heading}\n{source.text}"
    try:
        with capture_sources(initial=source.references):
            saved = saved_results.save(session, source.heading, source.text, now=now)
    except OSError:
        logger.exception("couldn't save the money check's source %s", source.heading)
        cut = source.text[:share]
        return f"{source.heading}\n{cut}\n[Cut here; the rest couldn't be saved.]"
    lines = saved.lines
    ending, end = _end(lines, min(_END_CHARS, share // 4))
    shown = min(lines_within(lines, share - len(end) - share // 3), ending - 1)
    money = _money(lines, shown, ending, share // 3)
    # The start takes the room the money lines left.
    shown = min(lines_within(lines, share - len(end) - sum(len(m) + 1 for m in money)), ending - 1)
    money = [line for line in money if int(line.split("|", 1)[0]) > shown]
    pointer = (
        f"[Cut here: {saved.chars:,} characters in all, {len(lines):,} lines. Read"
        f" saved/{saved.name}.txt with offset {shown + 1} for the rest, or SearchFiles in it."
    )
    return "\n".join(
        [
            source.heading,
            *lines[:shown],
            pointer + (" Lines further on that name money:]" if money else "]"),
            *money,
            f"[Its end, from line {ending}:]",
            end,
        ]
    )


def _end(lines: tuple[str, ...], chars: int) -> tuple[int, str]:
    """The line (from 1) a source's last `chars` characters start in, and those characters."""
    taken = lines_within(lines[::-1], chars)
    if taken:
        return len(lines) - taken + 1, "\n".join(lines[-taken:])
    return len(lines), lines[-1][-chars:]


def _money(lines: tuple[str, ...], shown: int, ending: int, room: int) -> list[str]:
    """Within `room`, the stretches of lines after the first `shown` up to line `ending` that
    name money, as `N|text`: each a figure's own line within an escaped JSON text, at most
    _AROUND characters either side of it."""
    found: list[str] = []
    used = 0
    for number in range(shown + 1, ending + 1):
        line, stop = lines[number - 1], -1
        for match in _MONEY.finditer(line):
            if match.start() < stop:
                continue
            start, stop = _around(line, match.start(), match.end())
            entry = (
                f"{number}|{'…' if start else ''}{line[start:stop]}"
                f"{'…' if stop < len(line) else ''}"
            )
            if used + len(entry) + 1 > room:
                return found
            found.append(entry)
            used += len(entry) + 1
    return found


def _around(line: str, at: int, end: int) -> tuple[int, int]:
    before, after = line.rfind("\\n", 0, at), line.find("\\n", end)
    start = max(0 if before < 0 else before + 2, at - _AROUND)
    return start, min(len(line) if after < 0 else after, end + _AROUND)
