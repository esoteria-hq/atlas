"""Returned cards (GLOSSARY: Returned card): a draft or held action whose send its connection turned
back, because the connection needs reconnecting, waits for the user's yes again instead of failing,
marked with when and through which connection; the yes it went on is spent and the rule its Send
carried dropped, so it never goes on the old yes. While a card's connection needs reconnecting,
returned or never pressed, the card is held by it (`held_by`): its yes is refused
(`approvals.approval_authority`), and the connection's stuck card is its one notice and count
(`api.stuck_connections`, `api.connection_holds`); one in a chat also puts up a Connect card there
for that app (`_ask_to_connect`). A payment keeps failing as before: it keeps its
own records. Grok Bot's draft rolls back to editable on a sign-in the same way
(`~/code/atlas-studies/grokbot/prompts/real-system-prompt/cards/CARD-STATES-AND-RELIABILITY.md:72`)."""

import sqlite3
from collections.abc import Collection
from typing import Final

from atlas.card_kinds import Family, facts
from atlas.store import (
    approvals,
    connect_cards,
    connections,
    custom_mcp,
    draft_rule_choices,
    sessions,
)
from atlas.store.approvals import Card
from atlas.store.db import transaction

_TURNED_BACK: Final[frozenset[Family]] = frozenset({"draft", "held_action"})


def held_by(database: sqlite3.Connection, card: Card) -> connections.Connection | None:
    """The connection `card` acts through while it needs reconnecting; None when it is well, or
    the card acts through none (a card carried out on the user's Mac)."""
    if card.connection_id is None:
        return None
    account = connections.find_connection(database, card.connection_id)
    return account if account is not None and account.state == "needs_reconnect" else None


def turn_back(database: sqlite3.Connection, card: Card, *, now: float) -> Card | None:
    """`card`, whose send ended with nothing gone while its connection needs reconnecting, waits
    again instead of failing. None, changing nothing, for a payment, a card whose connection is
    well, or one no longer `sending`."""
    lost = held_by(database, card)
    if lost is None or facts(card.kind).family not in _TURNED_BACK:
        return None
    with transaction(database):
        back = approvals.wait_again(database, card.id)
        if back is None:
            return None
        database.execute(
            "INSERT INTO returned_cards(card_id,connection_id,returned_at) VALUES(?,?,?) "
            "ON CONFLICT(card_id) DO UPDATE SET connection_id=excluded.connection_id,"
            "returned_at=excluded.returned_at",
            (card.id, lost.id, now),
        )
        draft_rule_choices.settle(database, card.id, "not_sent")
        _ask_to_connect(database, card, lost, now=now)
    return back


# What a Connect card under a returned chat card says it needs the app for, by the card's family.
_WHY: Final[dict[Family, str]] = {
    "draft": "to send this draft",
    "held_action": "to carry out this action",
}


def _ask_to_connect(
    database: sqlite3.Connection, card: Card, lost: connections.Connection, *, now: float
) -> None:
    """A chat's returned card gets Grok Bot's connect card in that chat, under the reply holding
    the card's call (`draft-sends.ts` `appendConnectCard`), one waiting per app in a chat: a
    custom connection's asks to reconnect that connection, named as the user named it. It carries
    no task: connecting settles it and wakes nothing, since the card's own fresh yes is what sends
    it."""
    if card.session_id not in sessions.in_chats(database, [card.session_id]):
        return
    server = custom_mcp.get(database, lost.id).url if lost.custom else ""
    connection_id = lost.id if lost.custom else None
    if any(
        each.connector == lost.provider
        and each.connection_id == connection_id
        and each.state == "waiting"
        for each in connect_cards.of_session(database, card.session_id)
    ):
        return
    connect_cards.ask(
        database,
        session_id=card.session_id,
        tool_call_id=card.tool_call_id,
        connector=lost.provider,
        why=_WHY[facts(card.kind).family],
        now=now,
        server_url=server,
        connection_id=connection_id,
    )


def marks(database: sqlite3.Connection, card_ids: Collection[str]) -> dict[str, tuple[float, str]]:
    """When and through which connection each of `card_ids` that was returned was, by card."""
    if not card_ids:
        return {}
    marks_ = ",".join("?" for _ in card_ids)
    rows = database.execute(
        f"SELECT card_id,returned_at,connection_id FROM returned_cards WHERE card_id IN ({marks_})",
        list(card_ids),
    ).fetchall()
    return {str(card_id): (float(at), str(connection_id)) for card_id, at, connection_id in rows}
