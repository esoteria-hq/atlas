"""What the Rolodex's log.md says of its readings, as code reads it."""

import datetime
import re
from dataclasses import dataclass
from pathlib import Path

from atlas import paths
from atlas.store.connections import Connection
from atlas.store.rolodex_pages import LOG, Change, Refused, head, read, write

_KIND = re.compile(r"[a-z][a-z -]*")
_HEADING = re.compile(r"^## \[(?P<at>[^\]]+)\] (?P<kind>[a-z][a-z -]*?) \| (?P<what>.*)$", re.M)
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_SOURCE_FILL = re.compile(r"^(?P<source>[^:]+): (?P<how>.*)$")


@dataclass(frozen=True)
class LogEntry:
    at: str
    kind: str
    what: str


@dataclass(frozen=True)
class FirstFill:
    """`done`: no source is owed a first fill and no lost sign-in stopped it; `going_on`: a source
    not stopped is still owed one; `reached_back_to`: the least far the sources still reading back
    have read; `people_left` is None until a source is read back."""

    begun: bool
    done: bool
    going_on: bool
    reached_back_to: datetime.date | None
    people_left: int | None = None
    stopped_by: Connection | None = None


@dataclass(frozen=True)
class SourceFill:
    done: bool
    back_to: datetime.date | None


def add(kind: str, what: str, *, at: str, by: str = "atlas") -> None:
    """Add one heading to the end of log.md, at `at` (YYYY-MM-DD HH:MM on the user's clock).
    Raises Refused for a kind or a what a heading can't hold, or when the log keeps changing."""
    # One line as `str.splitlines` counts them: log.md is read back with "\r" ending a line too.
    if not _KIND.fullmatch(kind) or not what.strip() or what.splitlines() != [what]:
        raise Refused("a heading is a kind (lowercase words) and a what on one line")
    heading = f"## [{at}] {kind} | {what.strip()}\n"
    for _ in range(3):
        log = read(LOG)
        if log is None:
            raise Refused("the Rolodex has no log.md yet")
        text = log.text if log.text.endswith("\n") else log.text + "\n"
        try:
            write([Change(LOG, text + heading, log.version)], by=by, why=f"log: {kind}")
            return
        except Refused as refused:
            if "changed since" not in str(refused):
                raise
    raise Refused("log.md kept changing: add the heading again")


def newest(text: str, headings: int) -> tuple[str, int]:
    """The end of log.md from its `headings`-th newest heading on, and how many it has."""
    starts = [m.start() for m in _HEADING.finditer(text)]
    if len(starts) <= headings:
        return text, len(starts)
    return text[starts[-headings] :], len(starts)


_ENTRIES: dict[Path, tuple[str, tuple[LogEntry, ...]]] = {}


def entries() -> list[LogEntry]:
    """Every heading of log.md, oldest first."""
    folder = paths.rolodex_dir()
    newest_head = head()
    if newest_head is not None:
        kept = _ENTRIES.get(folder)
        if kept is not None and kept[0] == newest_head:
            return list(kept[1])
    page = read(LOG)
    if page is None:
        return []
    found = tuple(
        LogEntry(m["at"].strip(), m["kind"].strip(), m["what"].strip())
        for m in _HEADING.finditer(page.text)
    )
    if newest_head is not None:
        if len(_ENTRIES) >= 16:
            _ENTRIES.clear()
        _ENTRIES[folder] = (newest_head, found)
    return list(found)


def fill_begun() -> bool:
    return any(entry.kind == "first fill" for entry in entries())


def source_fills() -> dict[str, list[SourceFill]]:
    """Each source's first fill headings, oldest first, by the source's name as the heading gives
    it; a heading naming no source is left out."""
    fills: dict[str, list[SourceFill]] = {}
    for entry in entries():
        said = _SOURCE_FILL.match(entry.what) if entry.kind == "first fill" else None
        if said is None:
            continue
        days = [datetime.date.fromisoformat(d) for d in _DATE.findall(said["how"]) if _is_day(d)]
        fills.setdefault(said["source"].strip().strip("`"), []).append(
            SourceFill(
                done=said["how"].lower().startswith("done"),
                back_to=min(days) if days else None,
            )
        )
    return fills


@dataclass(frozen=True)
class Accuracy:
    correct: int
    out_of_date: int
    made_up: int

    @property
    def checked(self) -> int:
        return self.correct + self.out_of_date + self.made_up


_GRADE = re.compile(r"(\d+)\s+(correct|out of date|made up)")


def accuracy() -> Accuracy:
    totals = {"correct": 0, "out of date": 0, "made up": 0}
    for entry in entries():
        if entry.kind == "lint":
            for count, grade in _GRADE.findall(entry.what):
                totals[grade] += int(count)
    return Accuracy(totals["correct"], totals["out of date"], totals["made up"])


def accuracy_said(score: Accuracy) -> str:
    if not score.checked:
        return "No claims checked yet: lint grades a sample after each reading.\n"
    share = 100 * score.correct / score.checked
    return (
        f"{score.checked} claims checked: {score.correct} correct ({share:.0f}%),"
        f" {score.out_of_date} out of date, {score.made_up} made up.\n"
    )


def _is_day(day: str) -> bool:
    try:
        datetime.date.fromisoformat(day)
    except ValueError:
        return False
    return True
