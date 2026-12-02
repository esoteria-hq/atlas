"""What the Rolodex reading hands the memory upkeep: a lasting fact the user wrote themselves, in
their own mail or Slack, as a "you said" line of the day's daily file with the message it came
from (.scratch/atlas-memory/spec.md, The Rolodex: the hand-over). The reading never writes USER.md
or MEMORY.md; the next upkeep pass reads the lines `handed_to_upkeep`, decides what each changes
as it does for what the user says to Atlas, and marks them `taken_by_upkeep` once its learnings
landed, so a pass that dies first reads them again and adds nothing twice.

Only the user's own words count: `own_words_hold` tells whether the words are in the part of the
message the user wrote, which the caller cuts from what it quotes or forwards.
"""

import re
from collections.abc import Sequence
from dataclasses import replace

from atlas.memory import daily
from atlas.memory.daily import Learned, Said, Status
from atlas.memory.files import file_lock, snapshot_lock
from atlas.memory.layout import RULES, Section

# A line the reading handed over, before and after the upkeep took it: never the learning itself,
# which the upkeep keeps as a line of its own.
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
    with file_lock(snapshot_lock()):
        for learning in learnings:
            daily.set_status(learning, "taken_by_upkeep")


def _handed() -> list[Learned]:
    """Every line the reading handed over, newest first."""
    return [each for each in daily.newest_first() if each.said.status in HANDED]


def _folded(words: str) -> str:
    return _SPACE.sub(" ", words.translate(_QUOTES).casefold()).strip()
