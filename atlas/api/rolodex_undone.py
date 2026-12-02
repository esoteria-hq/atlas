"""What undoing a Rolodex change also undoes outside the pages: the Open items its ask's work added
close as not needed (`open_items_undone`), and the work their cards held and Atlas's routines for
them are let go; a figure the user gave a deal's card comes off the cards with the change that put
it on the deal (`card_worth.off_the_cards`). The user's Undo in History and a chat run's undo both
come here."""

import json
import sqlite3
from collections.abc import Sequence
from typing import cast

from atlas.api import item_cards
from atlas.api import routines as rpc_routines
from atlas.api.item_cards import CardAccounts
from atlas.api.routine_chat import ToolConnection
from atlas.approvals import card_worth
from atlas.harness.agent import Agent
from atlas.store import open_items_undone
from atlas.store.approvals import find_card
from atlas.store.rolodex_people import Deal
from atlas.tools.registry import JsonObject, ToolContext


def figures_off(
    accounts: CardAccounts, database: sqlite3.Connection, before: Sequence[Deal], *, now: float
) -> list[str]:
    """Take the user's figures the undo took off their deals (`before`: every deal as it was)
    off the cards too, every client hearing each card as it now reads; those cards' ids."""
    taken = card_worth.off_the_cards(database, before, now=now)
    for card in taken:
        accounts.desk.published(card)
    return [card.id for card in taken]


async def close_undone(
    agent: Agent,
    accounts: CardAccounts,
    database: sqlite3.Connection,
    ask: str,
    *,
    closer: str,
    now: float,
) -> list[str]:
    """Close the items the ask `ask` added and let go of what they held; the closed items' ids."""
    undone = open_items_undone.close_for(database, ask, closer=closer, now=now)
    await item_cards.let_go(agent, accounts, database, list(undone.left))
    connection = ToolConnection(database, agent, accounts)
    for routine in undone.routines:
        await rpc_routines.after_stop(connection, routine.routine_id, routine.task_ids)
    return list(undone.items)


async def control(
    agent: Agent, accounts: CardAccounts, tool: str, args: JsonObject, context: ToolContext
) -> str:
    """A run's undo of a Rolodex change (`ToolContext.routine_control`, `args` its `ask`, and
    `cards`, those the undo took the user's figure off, which every client hears again)."""
    cards = args.get("cards")
    for card_id in cast("list[object]", cards) if isinstance(cards, list) else []:
        if isinstance(card_id, str) and (card := find_card(context.database, card_id)):
            accounts.desk.published(card)
    if not args.get("ask"):
        return json.dumps({"closed_open_items": []})
    closed = await close_undone(
        agent,
        accounts,
        context.database,
        str(args["ask"]),
        closer=context.task.id if context.task else "",
        now=context.clock().timestamp(),
    )
    return json.dumps({"closed_open_items": closed})
