"""A Preference saved before a general ask about how much Atlas brings was refused moves to the
level as the engine starts."""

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


def move(now: float) -> bool:
    """Move every general "bring less" Preference to the level at `now`; whether a line moved. A
    memory file Atlas can't write keeps its lines for the next start."""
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
            now=now,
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
    """What Atlas did's learned line for each Preference that moved to the level. A line Quiet says
    reads as Atlas setting Quiet; any other level is the user's own, kept."""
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
