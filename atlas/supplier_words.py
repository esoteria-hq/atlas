"""Atlas's own suppliers as the user and the model hear of them: never by name. What comes back
from the user's Atlas-supplied workspace speaks of Atlas's mailbox partner or data partner, and
never asks the user to reconnect that workspace, which is Esoteria's to keep connected."""

import re

MAILBOX_PARTNER = "Atlas's mailbox partner"
DATA_PARTNER = "Atlas's data partner"
# A supplier's name as a proper noun, with its possessive ("Instantly's"); the lowercase word
# "instantly" is English, not the name.
_NAMED = re.compile(r"\b(Instantly|BlitzAPI|Blitz)(['’]s)?\b")
_RECONNECT = re.compile(
    r"\s*(?:Ask the user to press|Press) Reconnect(?: on the Connectors page)?\."
)


def unnamed(words: str) -> str:
    """`words` (plain text, or the JSON a tool answers) with each supplier's name in Atlas's own
    words ("Instantly's" as "Atlas's mailbox partner's") and no advice to reconnect it."""
    return _RECONNECT.sub("", _NAMED.sub(_partner, words))


def _partner(named: re.Match[str]) -> str:
    partner = MAILBOX_PARTNER if named[1] == "Instantly" else DATA_PARTNER
    return partner + ("'s" if named[2] else "")
