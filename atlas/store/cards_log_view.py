"""The Cards log written out (`render`): the weekly number, then one short line per thing Atlas
brought, by day in the user's time zone, as markdown the Lessons review reads and `atlas trace
cards` prints. Each line names its card's id, so a lesson can cite the cards it rests on; a draft's
words and a message's text never appear."""

from collections.abc import Sequence
from datetime import datetime, tzinfo
from itertools import groupby
from typing import get_args

from atlas.store.card_fates import Fate
from atlas.store.cards_log import Line, Numbers

# The fates in the order `Fate` names them, so a fate added there is printed with no edit here.
_FATES: tuple[Fate, ...] = get_args(Fate.__value__)


def render(lines: Sequence[Line], numbers: Numbers, zone: tzinfo) -> str:
    """The numbers, then the lines oldest first under each day's heading."""
    out = ["## The number", "", *number_lines(numbers), "", "## Cards", ""]
    if not lines:
        out.append("Nothing Atlas brought on its own in that time.")
    for day, same in groupby(lines, key=lambda line: _day(line.at, zone)):
        out += [f"### {day}", "", *(_line(line, zone) for line in same), ""]
    return "\n".join(out).rstrip() + "\n"


def number_lines(numbers: Numbers) -> list[str]:
    """The weekly number as markdown list lines."""
    rate = numbers.acted_on_rate
    acted = f"- Acted on {numbers.acted_on} of {numbers.seen_asking} seen that asked something" + (
        f" ({rate:.0%})" if rate is not None else ""
    )
    reasons = ", ".join(
        f"{reason or 'no reason given'} {count}"
        for reason, count in sorted(numbers.dismissed_by_reason.items())
    )
    median = numbers.median_seconds_to_decide
    return [
        f"- Over {days(numbers.days)}: brought {numbers.brought}, seen {numbers.seen}",
        acted,
        "- " + ", ".join(f"{fate} {numbers.by_fate.get(fate, 0)}" for fate in _FATES),
        f"- Dismissed by reason: {reasons or 'none'}",
        f"- Rings a day {numbers.rings_a_day:.1f}; median time to decide "
        + (_duration(median) if median is not None else "none decided after being seen"),
    ]


def _line(line: Line, zone: tzinfo) -> str:
    parts = [datetime.fromtimestamp(line.at, zone).strftime("%H:%M"), _what(line)]
    parts.append(_started(line))
    if line.item:
        parts.append(f'item "{line.item}"')
    if line.money is not None:
        parts.append(
            f"{line.money.book.title()} {line.money.amount_cents / 100:,.0f} {line.money.currency}"
        )
    elif line.tag:
        parts.append(line.tag.title())
    if line.arrival:
        parts.append(line.arrival)
    if line.card is not None:
        seen = line.seen_at
        parts.append(f"seen {_clock(seen, zone)}" if seen is not None else "not seen")
    parts.append(_fate(line))
    if line.discussed:
        parts.append("discussed")
    if line.after:
        parts.append(line.after)
    if line.card_id:
        parts.append(f"card {line.card_id}")
    return "- " + " · ".join(parts)


def _what(line: Line) -> str:
    if line.card is None:
        return "nothing brought" + (f" ({line.why})" if line.why else "")
    return f'{line.kind} "{line.heading}"'


def _started(line: Line) -> str:
    start = line.started
    said = start.kind + (f" {start.app}" if start.app else "")
    if start.sender:
        said += f" from {start.sender}"
    if start.thread:
        said += f", thread {start.thread}"
    return said


def _fate(line: Line) -> str:
    said: str = line.fate
    if line.edited is not None:
        said += f" (changed about {line.edited:.0%})"
    if line.reason:
        said += f" ({line.reason})"
    if (seconds := line.seconds_to_decide) is not None:
        said += f" in {_duration(seconds)}"
    return said


def days(count: float) -> str:
    """`count` days in words: "1 day", "7 days"."""
    return f"{count:g} day" + ("" if count == 1 else "s")


def _day(at: float, zone: tzinfo) -> str:
    return datetime.fromtimestamp(at, zone).strftime("%a %-d %b %Y")


def _clock(at: float, zone: tzinfo) -> str:
    return datetime.fromtimestamp(at, zone).strftime("%-d %b %H:%M")


def _duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.0f}s"
    if seconds < 3600:
        return f"{seconds / 60:.0f}m"
    if seconds < 86400:
        return f"{seconds / 3600:.1f}h"
    return f"{seconds / 86400:.1f}d"
