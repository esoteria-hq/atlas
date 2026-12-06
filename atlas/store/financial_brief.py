"""What a money check reads first about the work behind its card."""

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

BRIEF_CHARS = 40_000
_POINTER_CHARS = 400
_LEAST_CHARS = 1_500
_END_CHARS = 1_000
_AROUND = 160
_MONEY = re.compile(
    r"[$€£¥₹]\s?\d"
    r"|\d(?:[\d,.]*\d)?\s?(?:k|m|bn)?\s?(?:USD|EUR|GBP|JPY|INR|CAD|AUD|dollars?|euros?|pounds?"
    r"|rupees?)\b"
    r"|\b(?:USD|EUR|GBP|JPY|INR|CAD|AUD)\s?\d",
    re.IGNORECASE,
)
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
    """`context` as the check first reads it, cut to BRIEF_CHARS with its cut sources saved under
    `session`; `references` are the whole context's."""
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
    shown = min(lines_within(lines, share - len(end) - sum(len(m) + 1 for m in money)), ending - 1)
    money = [line for line in money if int(line.split("|", 1)[0]) > shown]
    pointer = (
        f"[Cut here: {saved.chars:,} characters in all, {len(lines):,} lines. Read"
        f" {saved_results.saved_path(saved.name)} with offset {shown + 1} for the rest, or"
        " SearchFiles in it."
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
    taken = lines_within(lines[::-1], chars)
    if taken:
        return len(lines) - taken + 1, "\n".join(lines[-taken:])
    return len(lines), lines[-1][-chars:]


def _money(lines: tuple[str, ...], shown: int, ending: int, room: int) -> list[str]:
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
