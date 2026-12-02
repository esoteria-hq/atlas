"""Always allow {person} on a text card (`imessage.send`), Grok Bot's way: offered on a text to one
person with no files or private file links (`floor.send_clear`), a click only; it sends the text
and carries that person, added to the allowed recipients once the text went, as a draft's Allow
these recipients is (`store.text_allowances`). A group text, or one carrying a file, never offers
it (docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md, 2026-11-03)."""

import sqlite3

from atlas.store import text_allowances
from atlas.store.approvals import Card
from atlas.store.lifecycles import APPROVALS
from atlas.tools.action_decision.floor import send_clear
from atlas.tools.action_decision.sends import TEXT

NO_ALWAYS = "Only a text to one person, with no files, can always allow them."


def offers(card: Card) -> bool:
    """Whether `card` is a text whose Always allow names its one person."""
    return card.kind == TEXT and send_clear(card.kind, card.payload) and bool(card.payload["to"])


def always_allow(database: sqlite3.Connection, card: Card, *, now: float) -> None:
    """The user's Always allow on the text `card`: its person, added once the text went. Raises
    ValueError for a card that offers none."""
    if not offers(card):
        raise ValueError(NO_ALWAYS)
    payload = card.payload
    to, name = str(payload["to"]), str(payload["conversation"])
    text_allowances.choose(database, card.id, to, name, now=now)


def settle(database: sqlite3.Connection, card: Card, *, now: float) -> bool:
    """Once `card`'s text settled, the person its Always allow carried: added when it went,
    dropped when it didn't (failed, or Atlas can't tell). True when this settled it; nothing
    while it still goes, or for a card that carried no one."""
    if card.kind != TEXT or card.status in APPROVALS.group("in_play"):
        return False
    return text_allowances.settle(database, card.id, sent=card.status == "sent", now=now)
