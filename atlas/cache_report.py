"""`atlas cache`: how much of what this profile sent the model came back from the prompt cache,
by task, for each session's first run call apart from the rest, and by session, least cached first
(.scratch/context-and-cache/spec.md, Measurement)."""

import sqlite3
from collections.abc import Callable

from atlas.store.usage import cache_rates

_DAY = 24 * 60 * 60


def report(database: sqlite3.Connection, *, days: int, now: float) -> list[str]:
    """The report's lines for the last `days` days up to `now` (Unix seconds)."""
    rates = cache_rates(database, since=now - days * _DAY)
    sent = sum(each.input_tokens for each in rates.tasks)
    cached = sum(each.cached_tokens for each in rates.tasks)
    return [
        f"Cache over the last {days} day{'' if days == 1 else 's'}: {sent:,} input tokens,"
        f" {_share(cached, sent)} cached",
        "",
        "By task:",
        *(
            f"  {each.task:<20} {each.calls:>3} calls {each.input_tokens:>9,} tokens"
            f" {_share(each.cached_tokens, each.input_tokens):>5} cached"
            for each in rates.tasks
        ),
        "",
        "Run calls, each session's first apart from the rest:",
        *(
            f"  {name:<20} {each.calls:>3} calls {each.input_tokens:>9,} tokens"
            f" {_share(each.cached_tokens, each.input_tokens):>5} cached"
            for name, each in (("first", rates.first_runs), ("later", rates.later_runs))
        ),
        "",
        "Sessions, least cached first:",
        *(
            f"  {each.session_id:<36} {each.input_tokens:>9,} tokens"
            f" {_share(each.cached_tokens, each.input_tokens):>5} cached"
            for each in rates.sessions
        ),
    ]


def print_report(
    database: sqlite3.Connection, *, days: int, now: float, out: Callable[[str], None] = print
) -> None:
    for line in report(database, days=days, now=now):
        out(line)


def _share(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "0%"
