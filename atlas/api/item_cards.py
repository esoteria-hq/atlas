"""What later work does with an Open item's live cards
(.scratch/proactive-rounds/issues/04-news-joins-a-card-stale-cards-withdrawn.md): news about what
a card already asks joins it (`join`: that card's own work gets the news as Atlas's own message and
carries on with it, so there is never a second card for one decision), and a card whose ask is
already done or no longer applies is withdrawn (`withdraw`: its unfinished work stops, its pending
reviews with it, and What Atlas did shows it withdrawn by Atlas with the reason, Bring back kept).
A Wake-up the tidy-up started to redo a card the user is working on puts what changed on that card
as a note instead of joining it, and one whose card replaced it lets go of its stopped work
(`card_redos`). Only an item's live cards of Atlas's own work are named this way: never another
item's, a brief, the user's own work or a card not in front of them; an item closed as merged
names the item it was merged into, which its cards went to. `withdraw` also takes a draft still
waiting for the user that Atlas's own earlier work proposed (live 2026-11-14: a Wake-up's email to
Dana waited while the next Wake-up drafted a reply and could not take the first one back), named
by its approval id with the item its card belongs to, and withdraws it as `one_reply` withdraws a
replaced reply; a draft the user changed or has open in their editor stays, and every refusal
says it still waits."""

import asyncio
import json
import sqlite3
from contextlib import suppress
from typing import Protocol, cast

from atlas import card_kinds, config
from atlas.api.approval_cards import ApprovalDesk
from atlas.api.routines import RunAccounts
from atlas.approvals import thread_replies
from atlas.approvals.approvals import CardRefused
from atlas.harness.agent import Agent
from atlas.integrations.cloud_computer import Asker, CloudComputerError
from atlas.store import (
    action_reviews,
    approvals,
    card_redos,
    execution_attention,
    execution_cards,
    notifications,
    one_card,
    round_started,
    sessions,
    tasks,
    waits,
)
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS
from atlas.tools.registry import JsonObject, ToolContext, tool_error
from atlas.tools.untrusted import carries_a_secret

# The longest reason a withdrawn card shows.
_REASON_CHARS = 500


class CardAccounts(RunAccounts, Protocol):
    """The rep's accounts, with the desk that withdraws an approval card."""

    @property
    def desk(self) -> ApprovalDesk: ...


def join(agent: Agent, args: JsonObject, context: ToolContext) -> str:
    """Hand the news in `args` (`card`, `open_item`, `text`, `evidence`, checked by
    `PublishResultCard`) to that live card's own work, and keep this run's own card out of view.
    Work that ended carries on in a new follow-up of the card's (its own session, trigger and
    tools, its origin kept: `execution_cards.carries_on_card`), refused while the work queue is
    full as any new work is; work still waiting on something but the user's decision (a stuck
    card's fix) reads the news when it carries on. News never waits behind the user's decision:
    a card waiting on it is refused (`one_card.Withdraw`), unless the user is working on it, when
    the news goes on it as a note (`one_card.takes_a_note`,
    docs/adr/2026-11-16-news-never-waits-behind-the-users-decision.md). Work still at work (a
    task of it running or queued, a helper's too) carries on with it the same way, after: a
    message can't go in the middle of a turn, so the follow-up waits at pickup until that work
    ends (`open_item_runs`, docs/adr/2026-11-15-one-run-per-open-item.md). Work carrying on
    decides again how the card arrives (`notifications.decide_again`). A refusal names the
    move `one_card.where` takes
    instead, the same one a refused result or question names, so the user never sees two cards
    for one decision and the work is never sent back."""
    database, task = context.database, context.task
    assert task is not None
    own = execution_cards.owning_card(database, task.id)
    assert own is not None
    named = str(args["card"])
    refused = one_card.join_refusal(
        database, own, str(args["open_item"]), named, now=context.clock().timestamp()
    )
    if refused:
        return tool_error(refused)
    card = execution_cards.find(database, named)
    assert card is not None
    if one_card.takes_a_note(database, own, card.task_id):
        with transaction(database):
            card_redos.note(database, card.task_id, str(args["text"]).strip())
            execution_cards.keep_quiet(database, own)
        return json.dumps(
            {
                "message": "The note is on that card, after what it says; this run ends "
                "without a card of its own."
            }
        )
    occurrence = tasks.find(database, card.task_id)
    assert occurrence is not None
    current = tasks.current(database, occurrence.session_id)
    at_work = _at_work(database, card.task_id)
    news = _news(str(args["text"]), cast(list[str], args.get("evidence", [])))
    now = context.clock().timestamp()
    with transaction(database):
        if current is not None and not tasks.terminal(current) and not at_work:
            sessions.add_message(
                database,
                current.session_id,
                sessions.Message(
                    "user", news, display_metadata=sessions.DisplayMetadata(from_atlas=True)
                ),
                now=now,
                task_id=current.id,
            )
        else:
            if tasks.queued_count(database) >= config.execution_policy().queued_tasks:
                return tool_error(
                    "Atlas's work queue is full, so that card's work can't carry on with the news "
                    "now: record it on the Open item, and bring the item's check forward when it "
                    "needs work."
                )
            # Work still at work in that session stores its turn after this; a hidden opening
            # moves after it when the follow-up starts (`task_openings.moved_after_overtaking`).
            carried = agent.admit(
                occurrence.session_id,
                news,
                trigger=occurrence.trigger,
                toolset=occurrence.toolset,
                hidden=at_work,
            )
            database.execute(
                "INSERT INTO execution_followups VALUES(?,?)", (carried.id, card.task_id)
            )
            round_started.admitted(database, carried.id)
            database.execute(
                "UPDATE tasks SET status='ready',owner=NULL,lease_until=0 WHERE id=?",
                (carried.id,),
            )
        notifications.decide_again(database, card.task_id)
        execution_cards.keep_quiet(database, own)
    return json.dumps(
        {
            "message": "The news went to that card's work, which carries on with it; this run "
            "ends without a card of its own."
        }
    )


async def withdraw(
    agent: Agent, accounts: CardAccounts, args: JsonObject, context: ToolContext
) -> str:
    """Withdraw the live card `args["card"]` of the Open item `args["id"]` for `args["reason"]`:
    every unfinished task of its work stops, and a stuck card's own whose work already ended
    (helpers too, a page it parked let go, the reviews it prepared withdrawn as Atlas's), so none
    carries on as if the user had dismissed it; the card leaves the user's view for What Atlas
    did, saying why, with Bring back. Refused while any of its work is running, and whatever the
    card can't be withdrawn for comes back as the tool's error, stopping nothing."""
    database, task = context.database, context.task
    now = context.clock().timestamp()
    if task is None or not tasks.owned(database, task, now=now):
        return tool_error("Only the active owning task can withdraw a card.")
    if context.authority_guard:
        context.authority_guard()
    reason = args.get("reason")
    if not isinstance(reason, str) or not reason.strip() or len(reason) > _REASON_CHARS:
        return tool_error(
            f"Say why the card goes in reason, in the user's terms, at most {_REASON_CHARS} "
            "characters."
        )
    if carries_a_secret(reason):
        return tool_error("Keep credentials out of the reason.")
    named = str(args.get("card", ""))
    own = execution_cards.owning_card(database, task.id)
    card = execution_cards.find(database, named)
    if card is None and (draft := approvals.find_card(database, named)) is not None:
        card = _waiting_only_on(database, accounts.desk, draft, str(args.get("id", "")), own, now)
        if card is None:
            return _withdraw_draft(
                database, accounts.desk, draft, str(args.get("id", "")), reason.strip()
            )
    refused = one_card.takes_news(database, card, str(args.get("id", "")), own, now=now)
    if refused:
        return tool_error(refused)
    assert card is not None
    if _running(database, card.task_id):
        return tool_error(
            "That card's work is running right now; let it finish, then look at the card again."
        )
    try:
        stopped = execution_attention.withdraw(database, card.task_id, now, reason.strip())
    except ValueError as error:
        return tool_error(str(error))
    await let_go(agent, accounts, database, stopped)
    return json.dumps(
        {
            "card": card.task_id,
            "withdrawn": True,
            "message": "The card is withdrawn; the user sees why and can bring it back.",
        }
    )


async def let_go(
    agent: Agent, accounts: CardAccounts, database: sqlite3.Connection, stopped: list[str]
) -> None:
    """What the stopped work held: its helpers' runs, its pending reviews (withdrawn as Atlas's)
    and the cloud computer's hold on it."""
    for task_id in stopped:
        agent.stop_descendants(task_id)
        accounts.desk.withdraw_task(task_id)
        task = tasks.find(database, task_id)
        computer = accounts.cloud_computer
        if task is not None and computer is not None:
            with suppress(CloudComputerError, TimeoutError):
                async with asyncio.timeout(1):
                    await computer.revoke_task(
                        Asker(task.session_id, task.trigger, task.id, task.epoch)
                    )


async def let_go_replaced(
    agent: Agent, accounts: CardAccounts, card_id: str, context: ToolContext
) -> str:
    """Let go of what the stopped work of the card `card_id` held, once the calling work's card
    replaced it (`card_redos.replace`); refused for any other card."""
    database, task = context.database, context.task
    own = execution_cards.owning_card(database, task.id) if task else None
    redo = card_redos.of(database, own) if own else None
    if (
        redo is None
        or redo.card != card_id
        or not execution_attention.find(database, card_id).dismissed
    ):
        return tool_error("Only the work whose card replaced that card lets go of it.")
    stopped = [
        work for work, status, _ in execution_cards.family(database, card_id) if status == "stopped"
    ]
    await let_go(agent, accounts, database, stopped)
    return json.dumps({"card": card_id, "let_go": stopped})


def _waiting_only_on(
    database: sqlite3.Connection,
    desk: ApprovalDesk,
    draft: approvals.Card,
    item_id: str,
    own: str | None,
    now: float,
) -> execution_cards.Card | None:
    """The live card of the Open item `item_id` whose work waits on `draft` alone, so naming the
    draft names that card and it goes with it: dismissing only the draft would wake that work to
    redraft beside the work taking it back
    (docs/adr/2026-11-16-news-never-waits-behind-the-users-decision.md). None when the draft no
    longer waits or is the user's, or its card holds more, isn't in front of the user or is at
    work."""
    if draft.status != "pending" or thread_replies.theirs(draft, desk.editing):
        return None
    proposer = action_reviews.task_for(database, draft.id)
    work = (
        execution_cards.owning_card(database, proposer.id, discussions=False) if proposer else None
    )
    card = execution_cards.find(database, work) if work else None
    if (
        card is None
        or one_card.takes_news(database, card, item_id, own, now=now) is not None
        or _running(database, card.task_id)
    ):
        return None
    pending = [
        review
        for review in execution_cards.reviews(database, card.task_id)
        if (found := approvals.find_card(database, review)) is not None
        and found.status == "pending"
    ]
    return card if pending == [draft.id] else None


def _withdraw_draft(
    database: sqlite3.Connection,
    desk: ApprovalDesk,
    draft: approvals.Card,
    item_id: str,
    reason: str,
) -> str:
    """Withdraw `draft`, a draft waiting for the user that Atlas's own earlier work proposed,
    named with the Open item `item_id`, as `one_reply` withdraws a replaced reply: dismissed as
    Atlas's, `reason` shown on it, and the work waiting on it hears so. Refused, the draft still
    waiting, unless it is still a pending draft, of Atlas's own work (not a brief's), not the
    user's (`thread_replies.theirs`) and its card belongs to `item_id` (`one_card.surviving`)."""
    refused = _draft_refusal(database, desk, draft, item_id)
    if refused is None:
        try:
            desk.dismiss(draft.id, by=None, problem=reason)
        except CardRefused as error:
            refused = str(error)
    if refused is not None:
        current = approvals.find_card(database, draft.id)
        waits = current is not None and current.status == "pending"
        return tool_error(refused + (_STILL_WAITS if waits else ""))
    return json.dumps(
        {
            "card": draft.id,
            "withdrawn": True,
            "message": "The draft is withdrawn: the user sees it withdrawn by Atlas with your "
            "reason, and the work that proposed it hears so.",
        }
    )


# How a refused withdrawal of a card that still waits ends.
_STILL_WAITS = (
    " That card still waits for the user's decision: don't say it was withdrawn or replaced."
)


def _draft_refusal(
    database: sqlite3.Connection, desk: ApprovalDesk, draft: approvals.Card, item_id: str
) -> str | None:
    """Why the waiting card `draft` can't be withdrawn from work on the Open item `item_id`;
    None when it can."""
    if draft.status != "pending" or draft.kind not in card_kinds.in_family("draft"):
        return (
            "Only a draft still waiting for the user (an email, Slack message, text, invite or "
            "website send) is withdrawn by its approval_id; that card is not one, so leave it as "
            "it is."
        )
    proposer = action_reviews.task_for(database, draft.id)
    work = (
        execution_cards.owning_card(database, proposer.id, discussions=False) if proposer else None
    )
    owner = execution_cards.find(database, work) if work else None
    if (
        owner is None
        or execution_cards.is_brief(database, owner.task_id)
        or not execution_cards.atlas_initiated(database, owner.task_id)
    ):
        return (
            "That draft came from work the user asked for (a chat, a routine they saved, a brief), "
            "so it stays as it is."
        )
    if thread_replies.theirs(draft, desk.editing):
        return (
            "The user changed that draft, or has it open in their editor now, so it stays as they "
            "left it: build on it."
        )
    if owner.open_item_id is None:
        return (
            "The work that proposed that draft belongs to no Open item, so no item's work "
            "withdraws it."
        )
    belongs = one_card.surviving(database, owner.open_item_id)
    if belongs == one_card.surviving(database, item_id):
        return None
    return (
        f"That draft belongs with the Open item {belongs}, not the one you named: name that item "
        "to withdraw it."
    )


def _running(database: sqlite3.Connection, card_id: str) -> bool:
    """Whether any task of the card's own work (its occurrence, its follow-ups and their helpers)
    is running right now."""
    return any(status == "running" for _, status, _ in execution_cards.family(database, card_id))


def _at_work(database: sqlite3.Connection, card_id: str) -> bool:
    """Whether the card's own work is at work, a message unable to go in the middle of its turn:
    a task of it running or queued, or waiting on its helpers or a command."""
    return any(
        status in TASKS.group("going") or wait in waits.ON_ITS_WAY
        for _, status, wait in execution_cards.family(database, card_id)
    )


def _news(text: str, evidence: list[str]) -> str:
    """The news as Atlas's own message to the card's work, never the user's words."""
    facts = "".join(f"\n- {fact}" for fact in evidence)
    return (
        "[Atlas's own note, not a message from the user] Later work found news about what this "
        f"card asks:\n{text.strip()}"
        + (f"\nEvidence:{facts}" if facts else "")
        + "\nCarry this card's work on with it: update what you prepared and the card when the "
        "news changes them. When the news shows the Open item is over, close it with the card "
        "that tells the user so (PublishResultCard closes_item)."
    )
