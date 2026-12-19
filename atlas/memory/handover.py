"""What the Rolodex reading hands the memory upkeep: a lasting fact the user wrote themselves, in
their own mail or Slack, as a "you said" line of the day's daily file with the message it came
from.
"""

import re
from collections.abc import Sequence
from dataclasses import replace

from atlas.memory import daily
from atlas.memory.daily import Learned, Said, Status
from atlas.memory.files import file_lock, snapshot_lock
from atlas.memory.layout import RULES, Section

# A line the reading handed over, before and after the upkeep took it.
HANDED: tuple[Status, ...] = ("handed_to_upkeep", "taken_by_upkeep")
_SPACE = re.compile(r"\s+")
_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})


def own_words_hold(words: str, own: str) -> bool:
    """Whether `words` are in `own`, the user's own part of a message, as written: case, spacing
    and curly quote marks aside."""
    wanted = _folded(words)
    return bool(wanted) and wanted in _folded(own)


def hand_over(learning: str, section: Section, said: Said) -> Learned | None:
    """Keep what the reading found in the user's own words as a line `handed_to_upkeep` in the
    day's daily file, under the memory writer's lock; None when a line already holds those words
    from that message. Raises OSError when the file can't be written."""
    handed = replace(said, status="handed_to_upkeep")
    record = daily.learned(learning, RULES[section].target, section, handed)
    key = (record.said.message_id, record.said.words)
    with file_lock(snapshot_lock()):
        if any((each.said.message_id, each.said.words) == key for each in _handed()):
            return None
        daily.append([record])
    return record


def waiting(limit: int) -> list[Learned]:
    """The lines the upkeep hasn't taken yet, oldest first, at most `limit`."""
    found = [each for each in _handed() if each.said.status == "handed_to_upkeep"]
    return list(reversed(found))[:limit]


def taken(learnings: Sequence[Learned]) -> None:
    """Mark the lines the upkeep read, once its learnings from them landed. Raises OSError when a
    daily file can't be rewritten."""
    if not learnings:
        return
    with file_lock(snapshot_lock()):
        daily.set_statuses(learnings, "taken_by_upkeep")


def _handed() -> list[Learned]:
    return [each for each in daily.newest_first() if each.said.status in HANDED]


def _folded(words: str) -> str:
    return _SPACE.sub(" ", words.translate(_QUOTES).casefold()).strip()
