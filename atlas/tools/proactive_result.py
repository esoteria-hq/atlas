"""Explicit useful communication from proactive work; normal model text stays private. Atlas writes
the card (heading, what happened, the rep's next move on its own line, Grow/Save/Answer with its
reason, an estimated worth with what it is for, its arithmetic and its sources, a stuck reason with
its fix, the Open item it belongs to) and the engine checks it: a heading the heading check refuses,
a figure nothing in the work writes, a fix it can't carry out, a result saying nothing waits while
this work's approval or question waits (or words pointing at one when none does, `card_claims`), or
a card of Atlas's own work that names no open Open item, or a card of work nobody asked for that
hands the user something to do by hand (`hand_backs`), is refused for the model to write again
(docs/adr/2026-10-15-atlas-cards-are-written-by-atlas-and-checked-by-the-engine.md). An Open item
check's card is already its item's; a saved routine's run and the user's own work name none. News
about what a live card of the same item already asks joins that card instead (`join_card`,
`atlas.api.item_cards.join`), and this run brings no card of its own. A Wake-up the tidy-up started
to redo an item's card replaces that card, unless the user is working on it (`card_redos`)."""

import json
import sqlite3
from typing import cast

from atlas.integrations.cloud_computer_config import cloud_computer_configured
from atlas.store import (
    card_estimates,
    card_headings,
    card_redos,
    card_worth,
    connections,
    coordinator_reports,
    execution_attention,
    execution_cards,
    lost_access,
    one_card,
    open_item_notes,
    open_items,
    routine_stuck,
    stuck_cards,
    tasks,
)
from atlas.store.db import transaction
from atlas.tools import card_arrival, card_shapes, connect_first, hand_backs, useful_until
from atlas.tools.card_claims import NO_APPROVAL_CARD, points_at_a_card
from atlas.tools.open_item_words import KEEPS_ITS_OWN
from atlas.tools.registry import JsonObject, ToolContext, connectable, register, tool_error
from atlas.tools.tool_effects import Effects, cites_an_open_item

# What a routine's run hears once it waits for a reconnect; its step shows the first sentence.
_WAITS_FOR_RECONNECT = (
    "This run now waits for the user to reconnect that account, with no card of its own: the "
    "connection's own card asks the user once. Finish now; you carry on from here, told so, once "
    "it is reconnected."
)


async def proactive_result(args: JsonObject, context: ToolContext) -> str:
    if "join_card" not in args:
        if refused := await _close_first(args, context):
            return refused
        published = publish(args, context)
        replaced = json.loads(published).get("replaced")
        if replaced and context.routine_control is not None:
            # The card it replaced stopped its work; the engine lets go of what that work held.
            await context.routine_control("card_let_go", {"card": replaced}, context)
        return published
    if "closes_item" in args:
        return tool_error(
            "closes_item goes on a card of this work's own. News joined to another card is for "
            "that card's work, which closes the item with its own card."
        )
    owned = _owned(context)
    if isinstance(owned, str):
        return tool_error(owned)
    task, card = owned
    return await _join(args, context, card, tasks.root(context.database, task).id)


# How `closes_item` says why an item is over, as UpdateOpenItems' close does.
_CLOSES = frozenset({"done", "not needed", "dropped"})
# The most of the card's words the closing keeps as its evidence.
_CLOSING_EVIDENCE_CHARS = 2000


async def _close_first(args: JsonObject, context: ToolContext) -> str | None:
    """Close the Open item the card names when the card says it is over (`closes_item`), before
    the card is published, since publishing ends the run and no close can follow it; the card
    then belongs to the item this work closed. None when the card closes nothing or the item
    closed; the refusal otherwise, the item left as it was."""
    if "closes_item" not in args:
        return None
    if args["closes_item"] not in _CLOSES:
        return tool_error("Say why the item is over in closes_item: done, not needed or dropped.")
    if refused := card_shapes.refusal(args, connections.list_connections(context.database)):
        return tool_error(refused)
    owned = _owned(context)
    if isinstance(owned, str):
        return tool_error(owned)
    item = cast(str | None, args.get("open_item")) or owned[1].open_item_id
    found = open_items.get(context.database, item) if item else None
    if found is None:
        return tool_error(
            "Name the Open item this card closes in open_item, by the id UpdateOpenItems shows."
        )
    if found.status != "open":
        return None
    if context.routine_control is None:
        return tool_error("An Open item can't be closed here.")
    closing = {
        "action": "close",
        "id": found.id,
        "why": args["closes_item"],
        "evidence": str(args["text"])[:_CLOSING_EVIDENCE_CHARS],
    }
    closed = await context.routine_control("UpdateOpenItems", closing, context)
    return closed if "error" in json.loads(closed) else None


def publish(args: JsonObject, context: ToolContext) -> str:
    """Put the result on this work's own card once the engine's checks pass; a refusal says why
    for the model to write it again."""
    owned = _owned(context)
    if isinstance(owned, str):
        return tool_error(owned)
    task, card = owned
    return _publish(args, context, card, task, context.clock().timestamp())


def _owned(context: ToolContext) -> tuple[tasks.Task, execution_cards.Card] | str:
    """The running task and the card its work owns, or why there are none."""
    task = context.task
    if task is None or not tasks.owned(context.database, task, now=context.clock().timestamp()):
        return "Only the owning proactive task can publish its communication."
    destination = execution_cards.owning_card(context.database, task.id)
    card = execution_cards.find(context.database, destination) if destination else None
    if card is None:
        return "This task has no proactive communication destination."
    if context.authority_guard:
        context.authority_guard()
    return task, card


async def _join(
    args: JsonObject, context: ToolContext, card: execution_cards.Card, root_id: str
) -> str:
    """Hand this work's news to a live card of the same Open item instead of making a card of its
    own: checked here as far as this work goes, then by the engine against that card, which gives
    its work the news (`atlas.api.item_cards.join`)."""
    if refused := card_shapes.join_refusal(args):
        return tool_error(refused)
    item = cast(str | None, args.get("open_item")) or card.open_item_id
    if item is None:
        return tool_error(
            "Name the Open item the news is about in open_item: the card it joins is one of that "
            "item's live cards."
        )
    refused = _item_refusal(item, context, card, root_id)
    if refused:
        return tool_error(refused)
    if context.routine_control is None:
        return tool_error("News can't join another card here.")
    news = {
        "card": args["join_card"],
        "open_item": item,
        "text": args["text"],
        "evidence": args.get("evidence", []),
    }
    return await context.routine_control("card_join", news, context)


def _publish(
    args: JsonObject, context: ToolContext, card: execution_cards.Card, task: tasks.Task, now: float
) -> str:
    if refused := card_shapes.refusal(args, connections.list_connections(context.database)):
        return tool_error(refused)
    arrival = card_arrival.read(args, context)
    if isinstance(arrival, str):
        return tool_error(arrival)
    evidence = cast(list[str], args.get("evidence", []))
    files = cast(list[str], card_shapes.ids(args.get("prepared_files")))
    if set(files) - execution_cards.owned_files(context.database, card.task_id, files):
        return tool_error(
            "Link only files this card's own work prepared; another conversation's files "
            "stay where they are."
        )
    item = cast(str | None, args.get("open_item"))
    root_id = tasks.root(context.database, task).id
    reports = args.get("intent", "result") == "result" and "stuck_reason" not in args
    refused = _item_refusal(item, context, card, root_id, reports=reports)
    if refused:
        return tool_error(refused)
    moment = useful_until.read(args, context.database, card, root_id, now)
    if isinstance(moment, useful_until.Refusal):
        return tool_error(moment.why)
    stuck_reason = args.get("stuck_reason")
    estimate = card_shapes.estimate(args.get("estimate"))
    refused = _card_refusal(args, context, card.task_id, evidence, estimate)
    if refused:
        return tool_error(refused)
    source = "\n".join(
        [*evidence, execution_cards.given_words(context.database, context.session_id)]
    )
    title = card_headings.checked(args["title"], source)
    if title is not None and card_headings.holds_a_place(title):
        return tool_error(
            "The heading only names what woke this work. Write the card's own heading: what "
            "you found or prepared, in a few words."
        )
    if title is None:
        return tool_error(
            f"The heading can't go on the card: at most {card_headings.MOST_CHARS} characters "
            "in the user's terms, with no address, link or id, not starting with Atlas, no "
            "machine words, and only figures the sources write."
        )
    with transaction(context.database):
        # A routine's run that waits on a reconnect has no card of its own: the connection's own
        # stuck card tells the user once, and the run carries on by itself once reconnected.
        reconnect = (
            isinstance(stuck_reason, str)
            and args.get("stuck_fix") == "connect"
            and lost_access.wait_for(context.database, task.id, str(args.get("connector")))
        )
        refused = _one_card_refusal(args, context.database, card, item, reconnect, now)
        if refused:
            return tool_error(refused)
        show = execution_attention.publish(
            context.database,
            card.task_id,
            optional=cast(bool, args.get("optional_opportunity", False)),
            key=cast(str, args.get("opportunity_key", "")),
            evidence=evidence,
        )
        execution_cards.communicate(
            context.database,
            card.task_id,
            title=title,
            text=str(args["text"]),
            category=str(args["category"]),
            reason=str(args["reason"]),
            quiet=reconnect or not show,
            prepared_files=files,
            your_move=str(args.get("your_move") or "").strip(),
        )
        card_estimates.keep(context.database, card.task_id, estimate)
        useful_until.keep(context.database, card, root_id, moment)
        card_arrival.keep(context.database, card.task_id, arrival, now)
        if item := item or card.open_item_id:
            execution_cards.belong(context.database, card.task_id, item)
            if show:
                open_item_notes.told(context.database, item, card.task_id, title, now)
        replaced = (
            card_redos.replace(context.database, card.task_id, now)
            if show and not reconnect
            else None
        )
        if isinstance(stuck_reason, str) and not reconnect:
            _report_stuck(args, context, task, stuck_reason, now)
    if reconnect:
        return json.dumps({"message": _WAITS_FOR_RECONNECT})
    held = _held(context.database, card.task_id, show=show, now=now)
    message = held or "Useful communication retained on this card."
    if replaced:
        return json.dumps(
            {"message": f"{message} It replaces card {replaced}.", "replaced": replaced}
        )
    return json.dumps({"message": message})


def _report_stuck(
    args: JsonObject, context: ToolContext, task: tasks.Task, stuck_reason: str, now: float
) -> None:
    """Tell the Coordinator a routine's run is stuck; raise anything else's stuck card."""
    root = tasks.root(context.database, task)
    blocker = routine_stuck.Stuck(
        stuck_reason.strip(),
        cast(routine_stuck.Fix, args["stuck_fix"]),
        cast(str | None, args.get("connector")),
        str(args.get("question") or "").strip() or None,
    )
    if root.subagent_type == "routineRun":
        # A routine's run reports it is stuck to the Coordinator, which fixes it or shows the
        # routine as stuck on Routines; it raises no stuck card of its own.
        coordinator_reports.stuck(context.database, root.id, blocker, now)
        return
    if root.subagent_type == "openItemCheck":
        # Atlas's own stuck card waits for the Coordinator to raise it when worth asking.
        coordinator_reports.stuck(context.database, root.id, blocker, now)
    stuck_cards.stuck(
        context.database,
        task.id,
        blocker.reason,
        now=now,
        fix=cast(stuck_cards.Fix, blocker.fix),
        connector=blocker.connector,
        said=True,
    )


def _one_card_refusal(
    args: JsonObject,
    database: sqlite3.Connection,
    card: execution_cards.Card,
    item: str | None,
    reconnect: bool,
    now: float,
) -> str | None:
    """Why this card would be a second one, read inside the publishing transaction: a missing
    connection is one Connect card, and an Open item has one card. None when it is the only one."""
    connector = args.get("connector")
    if (
        isinstance(args.get("stuck_reason"), str)
        and args.get("stuck_fix") == "connect"
        and isinstance(connector, str)
        and not reconnect
        and (asking := stuck_cards.asking_to_connect(database, connector, besides=card.task_id))
    ):
        return (
            f"The user already has a card asking them to connect {connector} ({asking}); one "
            "missing connection is one card. Don't ask again: finish what you can without "
            "it and publish that, or end quietly; the work goes on once it's connected."
        )
    belongs_to = item or card.open_item_id
    if belongs_to:
        return one_card.refusal(one_card.where(database, card.task_id, belongs_to, now=now))
    return None


def _held(database: sqlite3.Connection, task_id: str, *, show: bool, now: float) -> str | None:
    """Why the card won't reach the user now, in the model's terms; None when it will."""
    if not show:
        return (
            "The card is held: the user dismissed this opportunity before, on the same"
            " evidence, so it stays quiet and they aren't told. It can come back only when the"
            " evidence changes materially."
        )
    attention = execution_attention.find(database, task_id)
    if attention.until_at is not None and attention.until_at > now:
        return "The card is held: the user set it aside until later, so they see it then, not now."
    return None


def _item_refusal(
    item: str | None,
    context: ToolContext,
    card: execution_cards.Card,
    root_id: str,
    *,
    reports: bool = False,
) -> str | None:
    """Why the card can't belong to the Open item named (None for keeping the one it has): a card
    of Atlas's own work belongs to an open item, or one this work closed, or, when it only
    `reports`, the closed item it already belonged to, so news that reached its work as the item
    closed is told without reopening it; a check's card is its item's. A saved routine's run and
    the user's own work need none."""
    if item is None:
        if (
            card.open_item_id is None
            and card.origin_kind != "routine"
            and execution_cards.atlas_initiated(context.database, root_id)
        ):
            return (
                "A card of your own work belongs to the Open item it is about. Find that item "
                "with UpdateOpenItems, or add it when there is none, and name its id in open_item."
            )
        return None
    if card.origin_kind == "check" and card.open_item_id and item != card.open_item_id:
        return (
            f"This check's card belongs to the Open item it follows up ({card.open_item_id}); "
            "leave out open_item. News about another item goes on that item: update it, and "
            "bring its check forward when it needs work now."
        )
    found = open_items.get(context.database, item)
    if found is None:
        return "Name the Open item by the id UpdateOpenItems gives it."
    if (
        found.status != "open"
        and not open_items.changed_last_by(context.database, item, root_id)
        and not (reports and card.open_item_id == found.id)
    ):
        return (
            "That Open item is closed. Name the open item this card is about, or add one when "
            "there is none. Reopen a closed item only for news that came after it closed."
        )
    return None


def _card_refusal(
    args: JsonObject,
    context: ToolContext,
    card_id: str,
    evidence: list[str],
    estimate: card_estimates.Estimate | None,
) -> str | None:
    """What the engine won't put on the card, read against the card's work: None when nothing."""
    stuck_reason = args.get("stuck_reason")
    if isinstance(stuck_reason, str) and args.get("stuck_fix") == "answer":
        root = tasks.root(context.database, context.task) if context.task else None
        if root is None or root.subagent_type != "routineRun":
            return (
                "Only a routine's run asks the user a question this way; choose connect, "
                "take_over or try_again."
            )
        question = args.get("question")
        if not isinstance(question, str) or not question.strip():
            return "With stuck_fix answer, write the one question the user answers in question."
        return None
    if isinstance(stuck_reason, str):
        refused = stuck_cards.refusal(
            context.database,
            card_id,
            args.get("stuck_fix"),
            args.get("connector"),
            has_computer=context.cloud_computer is not None and cloud_computer_configured(),
        )
        if refused:
            return refused
        instead = connect_first.instead_of_take_over(context, in_chat=False)
        if args.get("stuck_fix") == "take_over" and instead:
            return instead
        connector = args.get("connector")
        if (
            args.get("stuck_fix") == "connect"
            and isinstance(connector, str)
            and connectable(context, connector) is False
        ):
            # Its Connect would open a page that doesn't offer it (live-test-fixes, cards pass).
            return (
                f"This Atlas can't connect {connector!r} yet, so a Connect fix can't carry the "
                "work on. " + stuck_cards.NO_FIX
            )
    elif refused := hand_backs.refusal(args, context):
        return refused
    elif args.get("intent", "result") == "result" and execution_cards.waits_on_rep(
        context.database, card_id
    ):
        return (
            "An approval card or a question of this work waits on the user, so the result can't "
            "say nothing waits: publish it as prepared_action."
        )
    elif points_at_a_card(str(args["text"]), str(args.get("your_move") or "")):
        if not execution_cards.waits_on_rep(context.database, card_id):
            return NO_APPROVAL_CARD
    if estimate is not None and card_worth.worth_of_work(context.database, card_id) is not None:
        return (
            "This work reaches an open deal, so it is worth that deal: leave out estimate, "
            "which is only for work with no deal behind it."
        )
    source = "\n".join(
        [
            *evidence,
            execution_cards.given_words(context.database, context.session_id),
            f"${estimate.amount_cents / 100:,.2f}"
            if estimate and estimate.currency == "USD"
            else "",
        ]
    )
    your_move = args.get("your_move")
    words = [
        str(args["text"]),
        your_move if isinstance(your_move, str) else "",
        stuck_reason if isinstance(stuck_reason, str) else "",
    ]
    if estimate is not None:
        words += [estimate.basis, estimate.how, estimate.source]
    if any(card_headings.unwritten_dollars(said, source) for said in words):
        return (
            "The text names a dollar figure no evidence in this work writes; state only "
            "figures the sources show, and put Atlas's own guess of the worth in estimate."
        )
    return None


register(
    "PublishResultCard",
    {
        "description": (
            "Put this work's result on its card for the user. This ends the run and returns "
            "whether the card reaches the user now or why it is held. In background "
            "work your ordinary replies aren't shown to anyone; only this card is.\n"
            "Before you make a card, finish the research and preparation you can do, then "
            "answer these, in order, from the item's block and the cards in front of the user:\n"
            "1. Does the item already have a card, or did one about the same thing appear while "
            "you worked? Then put this on it with join_card, never a second card, unless an "
            "approval card or question of this work already waits on the user: this work's card "
            "is then in front of them, and this goes on it.\n"
            "2. Was this decision already asked (Decisions asked)? Then don't ask it again.\n"
            "3. Was the user already told this, with nothing new (Already told)? Then stay quiet.\n"
            "4. Are you asking for something you could do or make a good guess at yourself (pasting"
            " output, picking an obvious option, a sign-in you can read), or offering to do work "
            'you could do now ("shall I")? Then go back and do it; ask only when truly blocked.\n'
            "5. Does it carry nothing useful: no prepared action, checked result, real finding, "
            "reminder the user asked for or real blocker? Then end quietly; that's a normal "
            "outcome.\n"
            "A missing connection is one card for that app, shared by every item it blocks; "
            "never put that ask on an item's card. A result that asks the user to do something "
            "is not a result: make it a stuck card with its fix, or a question.\n"
            "Use it when there is something worth the user's attention: finished or prepared "
            "work, a meaningful development, an opportunity the evidence supports, a report or "
            "reminder that is due, or work that can't go on. Not for unchanged checks or "
            "bookkeeping.\n"
            "Creating or updating an Open item, recording a wait, and setting its next check "
            "are private bookkeeping, even on first discovery or when the promise has a future "
            "deadline. If these are the only new results, finish with an ordinary private reply; "
            "do not publish a card just to say you tracked it, will check later, or have not "
            "sent anything. Still deliver independently useful prepared or completed work, a "
            "meaningful development such as newly verified customer acceptance, a requested "
            "report or reminder that is due, or a genuine blocker or decision. Do useful "
            "preparation available now rather than defer it just to keep tracking quiet.\n"
            "The card has the same parts every time, each in its own place, so the user reads it "
            "at a glance:\n"
            "- title: the card's heading. The person or thing first, what it's about, one "
            "clause.\n"
            "- text: what happened: what changed and what you did or prepared, as you'd tell the "
            "user in passing. Plain words. On a stuck card, what you got done before you were "
            "stopped, never the blocker again: stuck_reason says that. With nothing done, a "
            "short line on what the work is for.\n"
            "- your_move: in a routine's run, what the user could do next that you can't do for "
            "them, and what it would let happen. Leave it out when there is nothing. It never "
            "waits on them: a draft or a question that needs their answer is its own card, and a "
            "stuck card says its fix in stuck_reason. A Wake-up or an Open item's check leaves it "
            "out: what the user must do there is a card with its button (the action's card, the "
            "Connect card, a question).\n"
            "- urgent: only when this can't wait for the user's next look, the specific "
            "unresolved reason; it may notify past the day's limit.\n"
            "- quiet: in work Atlas started itself, to bring a marginal card with no notice, "
            "the specific reason; never with urgent.\n"
            "- useful_until and useful_until_why: when the card is of no use after a known "
            "moment (the meeting it prepares for starts, a send-by time passes), that moment and "
            "why, so the card leaves then instead of at the end of the user's working day.\n"
            "Supporting detail (who said what and when, figures, links) goes in evidence, not in "
            "text. Never put your own bookkeeping on the card: Open items, what you could or "
            "couldn't read, tools or steps you took. If something you couldn't read changes what "
            "the user should do, say it in their terms, and as the Connect card when connecting "
            "an app would let you read it.\n"
            "- category: grow, save or answer, for the long-term outcome the evidence supports. "
            "The card shows Grow or Save beside a figure: the open deal the work reaches, else "
            "your estimate. With neither, it shows Answer. reason: why that category, in a "
            "sentence; it is kept with the card, not shown.\n"
            "- intent: result when nothing of this work waits on the user; prepared_action when "
            "an approval card or question it prepared does.\n"
            "- stuck_reason and stuck_fix: when the work can't go on, publish what you prepared "
            "(what happened in text), say in stuck_reason, one sentence, what you need and why, "
            "and choose the fix the user can press: connect (with connector, a provider "
            "id such as hubspot), take_over (the user acts on the cloud computer, as for a "
            "sign-in) or try_again (after a failure that may pass, such as an app that was "
            "down). A routine's run that needs a choice only the user can make chooses answer, "
            "with the one question in question. When no fix would get the "
            "work going, it isn't stuck: publish what you got done as a result, with no "
            "stuck_reason, or finish quietly.\n"
            "- estimate (optional): only when no open deal is behind the work, your own estimate "
            "of its worth: amount and currency; basis, what the money is for in a few words; how, "
            "the arithmetic, using only figures your sources show; and source, where those "
            "figures came from. It shows as Atlas's estimate. "
            "A possible opportunity, an estimate, a deal's amount and realised revenue are "
            "different things: never present an estimate as earned, and don't make one up to "
            "fill a category.\n"
            '- evidence: the facts the card rests on, folded under "Why" on the card: who said '
            "what and when, figures, links. State only figures your sources show.\n"
            "- optional_opportunity: true for a finding or prepared work the user may take or "
            "leave, never an offer to do it, with a stable opportunity_key for that goal and "
            "source. Real bills, deadlines and promises are not optional. A dismissed one stays "
            "quiet on the same evidence; only materially new evidence shows it again.\n"
            "- prepared_files: the ids of files this work made, so the user can open them. Each "
            "action card this work prepared reaches the user as its own card; don't describe "
            "them as done.\n"
            "- open_item: the id of the Open item this card belongs to, the thing the user has "
            "going on that it is about. Every card of your own work belongs to one: find it with "
            "UpdateOpenItems, or add it first when there is none; an item this work just closed "
            "as done takes the card reporting how it ended. An item has one card at a time; "
            "news for an item that has one goes to it (join_card). An Open item check's card is "
            "already its item's, and a saved routine's run or work the user asked for needs none.\n"
            "- closes_item: when this card tells the user its Open item is over (done, not "
            "needed or dropped), say which: the item closes as the card is published. Publishing "
            f"ends this run, so a close can't come after it. {KEEPS_ITS_OWN}\n"
            "- join_card: when what you found is news about something one of the item's live "
            "cards already asks, name that card here instead of making a second card for the "
            "same decision. Put the news in text (and evidence); title, category and reason "
            "aren't needed. That card's work gets the news and carries on with it, and this "
            "run ends without a card of its own. A card waiting on the user's decision takes no "
            "news, since its work reads it only once they decide: withdraw it when the news "
            "changes what it asks, and bring your own card.\n"
            "In a wake-up or an Open item check, if you need the user's answer to carry on, ask "
            "with AskUserQuestion instead: the question goes on this same card. A saved "
            "routine's run "
            "can't ask: report the blocker here."
        ),
        "parameters": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "title": {
                    "type": "string",
                    "maxLength": card_headings.MOST_CHARS,
                    "description": (
                        "The card's heading: the person or thing first, "
                        "what it's about, one clause."
                    ),
                },
                "text": {
                    "type": "string",
                    "maxLength": 12000,
                    "description": (
                        "Required. What happened: what changed and what you"
                        " did or prepared, in plain words."
                    ),
                },
                "your_move": {
                    "type": "string",
                    "maxLength": 1000,
                    "description": (
                        "What the user could do next themselves, and what it would let happen."
                    ),
                },
                "category": {
                    "type": "string",
                    "enum": ["grow", "save", "answer"],
                    "description": (
                        "grow, save or answer, for the long-term outcome the evidence supports."
                    ),
                },
                "reason": {
                    "type": "string",
                    "maxLength": 1000,
                    "description": (
                        "Why that category, in a sentence; kept with the card, not shown."
                    ),
                },
                "intent": {
                    "type": "string",
                    "enum": ["result", "prepared_action"],
                    "description": (
                        "result when nothing of this work waits on the "
                        "user; prepared_action when a card it prepared "
                        "does."
                    ),
                },
                "stuck_reason": {
                    "type": "string",
                    "maxLength": 1000,
                    "description": (
                        "When the work can't go on: one sentence (140 characters at most) of "
                        'what you need from the user and why ("Connect GitHub so Atlas can …").'
                    ),
                },
                "urgent": {
                    "type": "string",
                    "maxLength": 300,
                    "description": (
                        "Only when this can't wait for the user's next look: the specific, "
                        'unresolved reason ("the $24.90 Actions budget runs out tonight and '
                        'nobody has raised it"). Never for a deadline or money mention alone, '
                        "and never for something already told. It may notify past the day's limit."
                    ),
                },
                **card_arrival.QUIET,
                "stuck_fix": {
                    "type": "string",
                    "enum": ["connect", "take_over", "try_again", "answer"],
                    "description": (
                        "With stuck_reason: the fix the user can press: "
                        "connect, take_over, try_again or answer."
                    ),
                },
                "question": {
                    "type": "string",
                    "maxLength": 500,
                    "description": (
                        "With stuck_fix answer: the one question only the user can answer."
                    ),
                },
                "connector": {
                    "type": "string",
                    "maxLength": 80,
                    "description": (
                        "With stuck_fix connect: the provider id to connect, such as hubspot."
                    ),
                },
                "estimate": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "amount": {"type": "number", "exclusiveMinimum": 0},
                        "currency": {"type": "string", "minLength": 3, "maxLength": 3},
                        "basis": {"type": "string", "maxLength": 120},
                        "how": {"type": "string", "maxLength": 1000},
                        "source": {"type": "string", "maxLength": 1000},
                    },
                    "required": ["amount", "currency", "basis", "how", "source"],
                    "description": (
                        "Only with no open deal behind the work: your "
                        "estimate of its worth, from figures your sources "
                        "show."
                    ),
                },
                "optional_opportunity": {
                    "type": "boolean",
                    "description": "true for prepared work the user may take or leave.",
                },
                "opportunity_key": {
                    "type": "string",
                    "maxLength": 200,
                    "description": (
                        "With optional_opportunity: a stable key for that goal and source."
                    ),
                },
                "evidence": {
                    "type": "array",
                    "items": {"type": "string", "maxLength": 1000},
                    "maxItems": 16,
                    "description": (
                        "The facts the card rests on: who said what and when, figures, links."
                    ),
                },
                "prepared_files": {
                    "type": "array",
                    "items": {"type": "string", "maxLength": 200},
                    "maxItems": 8,
                    "description": ("The ids of files this work made, so the user can open them."),
                },
                "open_item": {
                    "type": "string",
                    "maxLength": 100,
                    "description": "The id of the Open item this card belongs to.",
                },
                "closes_item": {
                    "type": "string",
                    "enum": sorted(_CLOSES),
                    "description": (
                        "When the card tells the user its Open item is over: why, and the item "
                        "closes as the card is published."
                    ),
                },
                **useful_until.PROPERTIES,
                "join_card": {
                    "type": "string",
                    "maxLength": 100,
                    "description": (
                        "A live card of the item that already asks this; "
                        "the news goes on it instead of a new card."
                    ),
                },
            },
            "required": ["text"],
            # A card of its own needs what `card_shapes.refusal` checks; news for another card only
            # the card it joins (`card_shapes.join_refusal`).
            "anyOf": [{"required": ["join_card"]}, {"required": ["category", "title", "reason"]}],
        },
    },
    proactive_result,
    ends_run=True,
    namespace="atlas",
    step=("prepare", "a useful update"),
    effects=Effects(open_items=cites_an_open_item),
)
