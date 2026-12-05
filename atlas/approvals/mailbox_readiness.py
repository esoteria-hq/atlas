"""Whether a paid Sales quote's Atlas mailboxes can send yet: bought is not ready
(docs/adr/2026-10-13-stackless-atlas-supplies-sending-mailboxes.md)."""

import logging
from collections.abc import Collection
from typing import Final

import httpx

from atlas.approvals import mailbox_ends, mailbox_orders
from atlas.connections.reach import Reach, Using, atlas_supplied
from atlas.integrations import instantly_orders
from atlas.integrations.errors import ProviderError
from atlas.integrations.instantly_orders import Mailbox
from atlas.store import approvals as cards
from atlas.store import atlas_mailboxes, stackless_campaigns, tasks
from atlas.store.approvals import Card
from atlas.store.atlas_mailboxes import Readiness
from atlas.store.db import transaction

logger = logging.getLogger(__name__)

WAITING: Final = "mailboxes"
SLOW_AFTER = 24 * 3600.0
_READY = " Its Atlas mailboxes are ready to send now: carry on with the campaign."


async def readied(using: Using, reach: Reach, addresses: Collection[str]) -> Readiness:
    """How many of these Atlas mailboxes can send, as the workspace lists them now; one ending or
    ended never can. Raises ProviderError and httpx errors when the workspace can't be read."""
    database = using.database
    waiting = [m for m in atlas_mailboxes.of_addresses(database, addresses) if m.state == "ordered"]
    if waiting:
        listed = await reach.call(lambda key: instantly_orders.sending_accounts(reach.http, key))
        found = {account.address: account.ready for account in listed}
        unnamed = [m for m in waiting if not m.named and m.address in found]
        await mailbox_orders.name_for_rep(
            using, reach, [Mailbox(m.address, m.domain) for m in unnamed]
        )
        atlas_mailboxes.ready(database, [m.address for m in waiting if found.get(m.address)])
    standing = atlas_mailboxes.of_addresses(database, addresses)
    return Readiness(sum(mailbox.state == "ready" for mailbox in standing), len(addresses))


async def look(using: Using) -> list[Card]:
    """Look at each placed order getting ready and due a look now; the paid quotes' cards that
    changed. An order whose look fails, or not all ready yet, is looked at again later."""
    database, now = using.database, using.clock().timestamp()
    shown: list[Card] = []
    for order in atlas_mailboxes.getting_ready(database, now):
        later = now + mailbox_orders.READY_LOOK_AFTER
        reach = atlas_supplied(using)
        if reach is None or reach.connection.id != order.connection_id:
            atlas_mailboxes.look_ready_at(database, order.id, later)
            continue
        standing = atlas_mailboxes.mailboxes(database, order.id)
        before = sum(mailbox.state == "ready" for mailbox in standing)
        bought = [mailbox.address for mailbox in standing]
        try:
            readiness = await readied(using, reach, bought)
        except (ProviderError, httpx.HTTPError) as error:
            logger.warning("couldn't look at Atlas mailbox order %s: %s", order.id, error)
            atlas_mailboxes.look_ready_at(database, order.id, later)
            continue
        except Exception:
            logger.exception("looking at Atlas mailbox order %s failed", order.id)
            atlas_mailboxes.look_ready_at(database, order.id, later)
            continue
        if not readiness.every:
            _slow(using, order, readiness)
            atlas_mailboxes.look_ready_at(database, order.id, later)
            if readiness.ready > before and (card := cards.find_card(database, order.quote_id)):
                shown.append(card)
            continue
        shown.extend(_all_ready(using, cards.find_card(database, order.quote_id), bought))
    return shown


def _slow(using: Using, order: atlas_mailboxes.Order, readiness: Readiness) -> None:
    database, now = using.database, using.clock().timestamp()
    if order.told_not_ready or now < order.asked_at + SLOW_AFTER:
        return
    chat = mailbox_ends.chat_of(database, order)
    if chat is not None and mailbox_ends.replying(database, chat.session_id, now):
        return
    words = (
        f"Your {readiness.of:,} Atlas mailboxes are taking longer than usual to get ready:"
        f" {readiness.ready:,} of {readiness.of:,} are ready a day after Atlas bought them. Atlas"
        " keeps checking, and nothing is sent from them until every one is ready."
    )
    with transaction(database):
        if atlas_mailboxes.told_not_ready(database, order.id, at=now):
            mailbox_ends.say(database, chat, words, now)


def _all_ready(using: Using, card: Card | None, bought: list[str]) -> list[Card]:
    database, now = using.database, using.clock().timestamp()
    told = {card.id: mailbox_orders.told(database, card, _READY)} if card else {}
    waking: list[str] = []
    for task in tasks.list_tasks(database):
        funded = (
            stackless_campaigns.quote_for(database, task) if task.wait_reason == WAITING else None
        )
        if (
            task.status != "waiting"
            or funded is None
            or not set(bought) & set(funded.atlas_mailboxes)
        ):
            continue
        waking.append(task.id)
        if funded.quote_id not in told and (quote := cards.find_card(database, funded.quote_id)):
            told[quote.id] = mailbox_orders.told(database, quote, _READY)
    tasks.wake_waiting(database, waking, WAITING, now=now)
    return list(told.values())
