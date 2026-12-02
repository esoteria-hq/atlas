"""A Preference saved before a general ask about how much Atlas brings was refused
(`memory.how_much`) moves to the level as the engine starts: a "bring me less" sets Balanced to
Quiet, a level the user chose (Quiet, Eager) stays, and the line leaves Preferences, its remove in
the memory log naming the level that says it now, which What Atlas did reads as one learned line
(`learned`), never an action. The Decision model reads every Preference as the user's rule, and
live (2026-11-19) such a line put a buyer's mail to sleep. A Preference naming a topic, person or
kind stays, and so does a general ask for more, which Quiet would turn upside down: that one waits
for the user's yes on an offer (`asking_for_more`, `api.lessons_review_offers.eager`).

Each start reads what is there: the level first, then the lines out, so an engine stopped halfway
finishes on its next start and a start with no such line changes nothing."""

import logging
from collections.abc import Callable, Sequence

from atlas import bringing
from atlas.memory.addressing import as_you
from atlas.memory.how_much import asks_for_more, only_how_much
from atlas.memory.layout import Line
from atlas.memory.log import MemoryChange
from atlas.memory.sections import page_file
from atlas.memory.store import Logged, MemoryRefused, RepChange, change_for_rep, read_lines
from atlas.store.trail import Entry, Link

WHERE = "Settings › What Atlas brings you"


def move() -> bool:
    """Move every general "bring less" Preference to the level, as the module says; whether a
    line moved. A memory file Atlas can't write keeps its lines for the next start."""
    general = [line for line in read_lines("memory") or [] if _general(line)]
    if not general:
        return False
    if bringing.level() == "balanced":
        bringing.save_level("quiet")
    try:
        change_for_rep(
            "memory",
            _without(general),
            source=None,
            kept_out=lambda _: None,
            level=bringing.level(),
        )
    except MemoryRefused as refused:
        logging.getLogger(__name__).warning("Preferences kept their lines: %s", refused.refusal)
        return False
    return True


def asking_for_more() -> list[str]:
    """The Preferences that ask only for more, naming nothing ("be more proactive"), which the
    Eager level says; none when MEMORY.md can't be read."""
    return [
        line.text
        for line in read_lines("memory") or []
        if _how_much(line) and asks_for_more(line.text)
    ]


def learned(changes: Sequence[MemoryChange]) -> list[Entry]:
    """What Atlas did's learned line for each Preference that moved to the level (the memory
    log's remove naming its `level`), opening Settings' What Atlas brings you, where the level
    is. A line Quiet says reads as Atlas setting Quiet, since only Balanced or the user's own
    Quiet moves there; any other level is the user's own, kept."""
    entries: list[Entry] = []
    for change in changes:
        if change.op != "remove" or change.level is None:
            continue
        if change.level == "quiet":
            text = "Atlas set what it brings you to Quiet, from your Preferences"
        else:
            text = f"Atlas took a Preference out; what it brings you stays {change.level.title()}"
        entries.append(
            Entry(
                id=f"level:{change.id}",
                kind="learned",
                at=change.at,
                text=text,
                detail=(
                    f'Your Preference "{as_you(change.text)}" said only how much Atlas brings '
                    f"you, which {WHERE} decides, so Atlas took it out of Preferences."
                ),
                origin="memory",
                link=Link("settings", tab="bringing"),
            )
        )
    return entries


def _how_much(line: Line) -> bool:
    return page_file(line) == "preferences" and only_how_much(line.text)


def _general(line: Line) -> bool:
    return _how_much(line) and not asks_for_more(line.text)


def _without(general: list[Line]) -> Callable[[list[Line]], RepChange]:
    gone = {line.text for line in general}

    def change(lines: list[Line]) -> RepChange:
        kept = [line for line in lines if line.text not in gone]
        removed: Logged = [("remove", line.text, None) for line in lines if line.text in gone]
        return RepChange(kept, removed)

    return change
