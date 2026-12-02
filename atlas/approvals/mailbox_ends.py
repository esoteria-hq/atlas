"""Following a purchase of Atlas mailboxes to its end (`.scratch/stackless/spec.md`, Atlas
mailboxes): the run of the job each placed order has of its own (`store.atlas_mailboxes.job_of`),
which the engine runs (`atlas.api.engine_jobs`).

`RENEW_BEFORE` the mailboxes end, Atlas posts one renewal Quote card (`mailbox_renewals`) in the
chat that bought them, with its words and a notification, once the chat isn't replying (posting
into a run would break its history). That chat deleted, Atlas speaks of them in the newest chat a
renewal quote of theirs is in, else in a chat it starts for them ("Your Atlas mailboxes"), with a
finished task of its own for the notification, which the rep can write in as in any chat. Paid,
their end moves on and so does the job. At the end unrenewed: a renewal quote still waiting is
withdrawn, every campaign still sending from them pauses (here, then at the supplier), they are
ending (never sending again), Atlas tells the rep why in that chat and in each paused campaign's
own chat, and the supplier cancels them, which
deletes their mail there for good; the replies Atlas brought in stay in Atlas. Each is ended once
the supplier's cancel answers it cancelled, or no longer lists it; then the job rests. A cancel
that fails, or leaves any still ordered, is tried again by the job's backoff for those alone,
never asked twice once it went: the supplier's ordered mailboxes are read first."""

import json
import logging
import sqlite3
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from atlas import config
from atlas.approvals import mailbox_renewals
from atlas.approvals.mailbox_orders import day_of
from atlas.approvals.sales_quotes import propose
from atlas.campaign_types import Campaign
from atlas.connections import campaign_controls
from atlas.connections.reach import Using, atlas_supplied
from atlas.integrations import instantly_orders
from atlas.store import (
    action_reviews,
    atlas_balance,
    atlas_mailboxes,
    campaigns,
    jobs,
    notifications,
    sessions,
    stackless_campaigns,
    tasks,
)
from atlas.store import approvals as cards
from atlas.store import atlas_mailbox_renewals as renewals
from atlas.store.approvals import Card, JsonObject
from atlas.store.atlas_mailboxes import RENEW_BEFORE, AtlasMailbox, Order
from atlas.store.db import transaction
from atlas.store.sessions import DisplayMetadata, Message, ToolCall

logger = logging.getLogger(__name__)

# The step a renewal quote is posted under in the chat: Atlas's own, never a tool the model calls.
RENEWAL_STEP = "ProposeMailboxRenewal"
# How soon Atlas tries again to say something in a chat that was replying, or to price a renewal
# the price list couldn't, in seconds.
_LATER = 60.0
_UNPRICED_LATER = 3600.0
# The title of a chat Atlas starts for a purchase whose chats are deleted.
CHAT_TITLE = "Your Atlas mailboxes"


@dataclass(frozen=True)
class Chat:
    """Where Atlas speaks of a purchase: the chat, and the task its notifications are on."""

    session_id: str
    task_id: str | None


class NotEnded(Exception):
    """The supplier couldn't be asked to end the mailboxes now: the job tries again later."""


async def follow(
    using: Using, job_id: str, posted: Callable[[Card], None], changed: Callable[[Card], None]
) -> dict[str, int]:
    """One run of the order's job: offer the renewal once it is due, end the mailboxes once
    their end has come, and tell the rep what is waiting to be told; `posted` hears of a renewal
    card, `changed` of a card it withdrew. Raises NotEnded (and the supplier's errors) while the
    supplier hasn't ended mailboxes that are ending."""
    database, now = using.database, using.clock().timestamp()
    order = atlas_mailboxes.find_order(database, atlas_mailboxes.order_in(job_id))
    if order is None or order.state != "placed":
        jobs.run_at(database, job_id, jobs.RESTING)
        return {"gone": 1}
    mine = atlas_mailboxes.mailboxes(database, order.id)
    live = [mailbox for mailbox in mine if mailbox.state in atlas_mailboxes.LIVE]
    counts: Counter[str] = Counter()
    if live:
        ends_at = max(mailbox.ends_at for mailbox in live)
        if now < ends_at - RENEW_BEFORE:
            jobs.run_at(database, job_id, ends_at - RENEW_BEFORE)
            return {"waiting": 1}
        if now < ends_at:
            return _renewal(using, order, live, ends_at, job_id, posted)
        lapsed = _lapse(using, order, live, ends_at, changed)
        if lapsed is None:
            jobs.run_at(database, job_id, now + _LATER)
            return {"paying": 1}
        for campaign in lapsed:
            await _paused_there(campaign, using)
        counts["paused"] += len(lapsed)
    untold = _tell(using, order)
    counts["ended"] += await _end(using, order)
    jobs.run_at(database, job_id, now + _LATER if untold else jobs.RESTING)
    return dict(counts)


def _renewal(
    using: Using,
    order: Order,
    live: list[AtlasMailbox],
    ends_at: float,
    job_id: str,
    posted: Callable[[Card], None],
) -> dict[str, int]:
    """Post the renewal quote for the order's end `ends_at` in the chat that bought them (or, that
    deleted, where Atlas speaks of them: `chat_of`), once, and not while one the rep asked for
    waits; the job then runs again at the end."""
    database, now = using.database, using.clock().timestamp()
    offers = renewals.offers_for(database, order.id, ends_at)
    if any(not offer.asked for offer in offers) or mailbox_renewals.waiting(
        database, order.id, ends_at
    ):
        jobs.run_at(database, job_id, ends_at)
        return {"offered": 0}
    chat = chat_of(database, order)
    if chat is not None and replying(database, chat.session_id, now):
        jobs.run_at(database, job_id, min(now + _LATER, ends_at))
        return {"replying": 1}
    available = atlas_balance.read(database).available
    payload = mailbox_renewals.offer(order, live, config.price_list(), available=available, now=now)
    if payload is None:
        logger.warning("Atlas mailbox order %s can't be priced for renewal yet", order.id)
        jobs.run_at(database, job_id, min(now + _UNPRICED_LATER, ends_at))
        return {"unpriced": 1}
    with transaction(database):
        card = _posted(database, chat, payload, now)
        renewals.offered(database, card.id, order.id, renews=ends_at, at=now)
        jobs.run_at(database, job_id, ends_at)
    posted(card)
    return {"offered": 1}


def _posted(
    database: sqlite3.Connection, chat: Chat | None, payload: JsonObject, now: float
) -> Card:
    """The renewal quote in `chat` (None: a chat Atlas starts for it), under Atlas's own step with
    its words, and its notification on that chat's task."""
    call_id = f"renewal-{uuid.uuid4().hex}"
    session_id = chat.session_id if chat else _started(database, now)
    card = propose(database, session_id=session_id, tool_call_id=call_id, payload=payload, now=now)
    cards.set_heading(database, card.id, mailbox_renewals.HEADING)
    count, ends = int(payload["renewing"]["mailboxes"]), day_of(payload["renewing"]["ends_at"])
    said = (
        f"Your {count:,} Atlas mailboxes end on {ends}. To keep them, choose how many months below"
        " and press Pay and renew; otherwise they end that day, and any campaign still sending"
        " from them pauses."
    )
    call = ToolCall(call_id, RENEWAL_STEP, "{}")
    shown = DisplayMetadata(posted=True)
    first = sessions.add_message(
        database,
        session_id,
        Message("assistant", said, tool_calls=[call], display_metadata=shown),
        now=now,
    )
    result = {"approval_id": card.id, **mailbox_renewals.told_the_model(payload)}
    sessions.add_message(
        database,
        session_id,
        Message(
            "tool",
            json.dumps(result),
            tool_call_id=call_id,
            tool_name=RENEWAL_STEP,
            display_metadata=DisplayMetadata(ok=True, summary="Atlas proposed renewing them."),
        ),
        now=now,
    )
    task_id = chat.task_id if chat else tasks.posted(database, session_id, first, now=now).id
    if task_id is not None:
        heading = mailbox_renewals.HEADING
        notifications.card_posted(database, task_id, session_id, card.id, heading, now)
    return card


def chat_of(database: sqlite3.Connection, order: Order) -> Chat | None:
    """The chat Atlas speaks of the order in: the one that bought them, else the newest chat a
    renewal quote of theirs is in; None once each is deleted, when Atlas starts one (`_started`)."""
    bought_with = cards.find_card(database, order.quote_id)
    if bought_with is not None:
        task = action_reviews.task_for(database, bought_with.id)
        return Chat(bought_with.session_id, task.id if task else None)
    for quote_id in renewals.quotes_of(database, order.id):
        if (card := cards.find_card(database, quote_id)) is not None:
            task = tasks.latest_top_level(database, card.session_id)
            return Chat(card.session_id, task.id if task else None)
    return None


def _started(database: sqlite3.Connection, now: float) -> str:
    """A chat Atlas starts to speak of a purchase in, listed with the rep's as `CHAT_TITLE`."""
    session_id = uuid.uuid4().hex
    model = config.language_model().model
    sessions.create_session(database, session_id, source="chat", model=model, now=now)
    sessions.set_title(database, session_id, CHAT_TITLE, source="derived")
    return session_id


def replying(database: sqlite3.Connection, session_id: str, now: float) -> bool:
    """Whether a run is going in the chat now."""
    return any(
        task.status == "running" and task.lease_until > now
        for task in tasks.list_tasks(database, session_id)
    )


def _lapse(
    using: Using,
    order: Order,
    live: list[AtlasMailbox],
    ends_at: float,
    changed: Callable[[Card], None],
) -> list[Campaign] | None:
    """The order's mailboxes reached their end unrenewed, in one write: each renewal quote still
    waiting withdrawn, every campaign sending from them paused, the mailboxes ending, and what
    to tell the rep kept for each chat it concerns. The campaigns it paused; None, changing
    nothing, while the rep's Pay on a renewal is under way."""
    database, now = using.database, using.clock().timestamp()
    waiting = mailbox_renewals.waiting(database, order.id, ends_at)
    if any(card.status == "sending" for card in waiting):
        return None
    sending = stackless_campaigns.sending_from(database, [mailbox.address for mailbox in live])
    problem = "Your Atlas mailboxes ended before this was paid."
    with transaction(database):
        withdrawn = [
            dismissed
            for card in waiting
            if (dismissed := cards.dismiss(database, card.id, now=now, problem=problem))
        ]
        for campaign in sending:
            campaigns.pause_for_safety(database, campaign.id, campaign.origin_task_id, now=now)
        atlas_mailboxes.ending(database, order.id)
        _keep_telling(database, order, sending, len(live), ends_at)
    for card in withdrawn:
        changed(card)
    return sending


def _keep_telling(
    database: sqlite3.Connection,
    order: Order,
    paused: list[Campaign],
    count: int,
    ends_at: float,
) -> None:
    """What to tell the rep of the end: in the chat Atlas speaks of them in (`chat_of`; none left:
    a chat it starts, `_tell`), that they ended and which campaigns paused; in each paused
    campaign's own chat besides, that it paused and why."""
    ended_on = day_of(ends_at)
    kept = " The replies Atlas already brought in stay in Atlas."
    chat = chat_of(database, order)
    words = (
        f"Your {count:,} Atlas mailboxes ended on {ended_on}: they weren't renewed, so Atlas"
        " ended them."
    )
    if paused:
        named = ", ".join(f"“{campaign.plan.name}”" for campaign in paused)
        words += f" It paused {named}, which sent from them."
    renewals.tell(
        database,
        order.id,
        chat.session_id if chat else None,
        chat.task_id if chat else None,
        words + kept,
    )
    for campaign in paused:
        origin = tasks.find(database, campaign.origin_task_id)
        root = tasks.root(database, origin) if origin else None
        if root is None or (chat and root.session_id == chat.session_id):
            continue
        words = (
            f"Atlas paused the campaign “{campaign.plan.name}”: the Atlas mailboxes it sends from"
            f" ended on {ended_on}, as they weren't renewed."
        )
        renewals.tell(database, order.id, root.session_id, root.id, words + kept)


async def _paused_there(campaign: Campaign, using: Using) -> None:
    """The campaign paused locally pauses at the supplier too; a pause that doesn't land there is
    found by its next check, and the mailboxes' end stops it sending anyway."""
    try:
        await campaign_controls.pause(campaign.id, using)
    except Exception:
        # The end goes on: cancelling the mailboxes stops what this pause didn't.
        logger.exception("pausing campaign %s at its supplier failed", campaign.id)


def _tell(using: Using, order: Order) -> int:
    """Say what is waiting to be told of the order's end in each chat not replying now, each with
    its notification; one whose chat was deleted (or that had none left) in the chat Atlas speaks
    of them in now, else one it starts. How many are still waiting."""
    database, now = using.database, using.clock().timestamp()
    left = 0
    for notice in renewals.untold(database, order.id):
        chat = (
            Chat(notice.session_id, notice.task_id)
            if notice.session_id
            else chat_of(database, order)
        )
        if chat is not None and replying(database, chat.session_id, now):
            left += 1
            continue
        with transaction(database):
            say(database, chat, notice.words, now)
            renewals.told(database, notice.id, at=now)
    return left


def say(database: sqlite3.Connection, chat: Chat | None, words: str, now: float) -> None:
    """Atlas says `words` by itself in `chat` (None: a chat it starts for them, with a finished
    task of its own the rep writes in), as a reply of its own; no notification, since nothing
    waits on the rep (.scratch/card-system/spec.md decision 12). The chat isn't replying
    (`replying`)."""
    with transaction(database):
        session_id = chat.session_id if chat else _started(database, now)
        said = Message("assistant", words, display_metadata=DisplayMetadata(posted=True))
        first = sessions.add_message(database, session_id, said, now=now)
        if chat is None:
            tasks.posted(database, session_id, first, now=now)


async def _end(using: Using, order: Order) -> int:
    """Have the supplier end the order's ending mailboxes, unless it already has (its ordered
    mailboxes are read first, so a cancel that went is never asked again); how many ended: those
    it no longer lists and those its cancel answered cancelled, no others. Raises NotEnded while
    any is still ordered there, and ProviderError and httpx errors while it can't be asked."""
    database = using.database
    ending = [
        m.address for m in atlas_mailboxes.mailboxes(database, order.id) if m.state == "ending"
    ]
    if not ending:
        return 0
    reach = atlas_supplied(using)
    if reach is None or reach.connection.id != order.connection_id:
        raise NotEnded("the Atlas-supplied workspace they were bought in isn't connected")
    listed = await reach.call(lambda key: instantly_orders.ordered_mailboxes(reach.http, key))
    ordered = {mailbox.address for mailbox in listed}
    still = [address for address in ending if address in ordered]
    cancelled = (
        set(await reach.call(lambda key: instantly_orders.cancel(reach.http, key, still)))
        if still
        else set[str]()
    )
    gone = [address for address in ending if address not in ordered or address in cancelled]
    atlas_mailboxes.ended(database, gone)
    if len(gone) < len(ending):
        raise NotEnded(f"the supplier hasn't cancelled {len(ending) - len(gone):,} of them yet")
    return len(gone)
