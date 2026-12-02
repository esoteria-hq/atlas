"""The action decision when a call's card is made (`decide_card`): given the card the call
proposed, its run, the user's settings and the turn's state, and the reviewer, whether its action
goes now and what let it go, waits for the user (on its own card, or on an Auto Review card holding
it), is asked about in the chat, waits in a Subagent's parent's chat, goes back to a Subagent as
its draft, is left to a Round's Open item's check, or is refused. Its rules, in the order they
apply:

1. the card is this step's, and the task still owns its run;
2. work the user's own words didn't start doesn't propose again a reply the user dismissed or
   saved to Drafts (`dismissed_repeats`): it is refused, told which, and forgotten unseen,
   before anything could let it go;
   nor a send it already made, waiting or gone in the last day (`send_repeats`; the user's Run
   now is their ask, and a run of a routine repeats no send of another run of it): it
   repeats that card, named to the run, and is forgotten unseen, so one send goes once;
3. the card goes at once (`at_once`): the send policy for a card reaching people (`sends`), else
   the edit policy (`edits`), then Auto Review as its card runs
   (`auto_review_gate.as_its_card_runs`), under the task's authority;
4. a Round's work brings no card (`run_rules`): the Round's own card is left to its Open item's
   check, and its Subagents' go back as their drafts;
5. a computerUse Subagent's website send waits in its parent's chat, or goes back to its report;
6. Stacked execution (`stacked_sales.decide`);
7. a Subagent's card goes back to it as its draft; any other waits for the user on its own card.

It may make an Auto Review card and keep a block (step 3); it never carries the card out, moves
or withdraws it: the executor does (`carry_out`)."""

import json

from atlas.approvals import dismissed_repeats, send_repeats
from atlas.authority import AuthorityChanged
from atlas.integrations.providers import Providers
from atlas.store import action_reviews, tasks
from atlas.store.approvals import Card
from atlas.store.card_outcomes import SavedToDrafts
from atlas.store.requested_actions import Allowed
from atlas.tools import auto_review_gate, stacked_sales
from atlas.tools.action_decision import edits, run_rules, sends
from atlas.tools.action_decision.decision import (
    CardDecision,
    GoesNow,
    LeftToCheck,
    Refused,
    Repeats,
    Review,
    WaitsInParentChat,
    WaitsOnCard,
    Withdraws,
    Withheld,
)
from atlas.tools.action_decision.floor import site_send_clear
from atlas.tools.tool_context import ToolContext
from atlas.tools.tool_outcome import tool_error

NOT_THIS_STEP = "The action does not belong to this task step."
TASK_STOPPED = "This task was stopped or its execution owner changed."
_NOT_PRESSED = (
    "Nothing was pressed: the user hasn't asked for this exact send. Report it in your final "
    "message with Status: blocked (the site, the button and exactly what it sends) so Atlas can "
    "ask the user; on their yes Atlas continues you to press it."
)
_CHANGED_DRAFT = (
    "Nothing was sent. A waiting draft is not permission to send changed contents or recipients, "
    "or a draft just made this turn. Use DraftExternalMessage to show the revised or new draft "
    "for review and wait for the user's later Send."
)


async def decide_card(card: Card | None, proposed: str, context: ToolContext) -> CardDecision:
    """The one decision on `card`, which the running call just proposed and said `proposed` of
    (None when the id it gave names no card), in `context`, a context with a task. It binds the
    card to the task."""
    task, run = context.task, context.run
    assert task is not None
    if (
        card is None
        or card.session_id != context.session_id
        or card.tool_call_id != context.tool_call_id
    ):
        return Refused.because(NOT_THIS_STEP)
    if not tasks.owned(context.database, task, now=context.clock().timestamp()):
        return Refused.because(TASK_STOPPED, withdraws=Withdraws(card) if run.subagent else None)
    action_reviews.bind(context.database, card.id, task)
    if not run.users_words and (dismissed := dismissed_repeats.repeats(context.database, card)):
        return Refused.because(dismissed_before(dismissed), withdraws=Withdraws(card, unseen=True))
    if (
        not run.users_words
        and sends.reaches_people(card)
        and (
            sent := send_repeats.repeats(
                context.database, card, task, now=context.clock().timestamp()
            )
        )
    ):
        return Repeats(sent.status, withdraws=Withdraws(card, unseen=True), of=sent)
    site_send = run_rules.sends_its_own(card, run)
    if (goes := await _goes_at_once(card, context)) is not None:
        if site_send and isinstance(goes, WaitsOnCard) and goes.card_id == card.id:
            # Auto Review blocked it: it goes Grok Bot's way, as one that didn't go now.
            return _site_send_waits(card, context)
        return goes
    if run_rules.brings_no_card(run) and not run.subagent:
        return LeftToCheck(tool_error(run_rules.ROUND), withdraws=Withdraws(card))
    # A Round's Subagent's website send neither waits in the Round's session nor is reported to
    # be pressed: it goes back as its draft, below.
    if site_send and not run_rules.brings_no_card(run):
        return _site_send_waits(card, context)
    if (stacked := await stacked_sales.decide(card, context)) is not None:
        return stacked
    if run.subagent:
        return Withheld(run_rules.withheld(card), withdraws=Withdraws(card))
    return WaitsOnCard(proposed, card.id)


def dismissed_before(repeated: dismissed_repeats.Repeated) -> str:
    """What a run is told of a card it proposed again after the user dismissed it, or saved it
    to their mailbox's Drafts."""
    earlier = repeated.earlier
    if isinstance(saved := repeated.outcome.reason, SavedToDrafts):
        return (
            f"Nothing was proposed: the user saved this reply to their {saved.mailbox} Drafts "
            f"before ({earlier.summary}), and it is waiting there. Don't propose it again or "
            "send it another way. It can come back only when a newer email arrives on its "
            "thread, or the user asks for it."
        )
    return (
        f"Nothing was proposed: the user dismissed this before ({earlier.summary}), and "
        "nothing new has arrived since. Don't propose it again or do it another way. It can come "
        "back only when a newer email arrives on its thread, or the user asks for it."
    )


async def at_once(
    card: Card, context: ToolContext, *, confirmed_draft: bool = False
) -> Allowed | Review | None:
    """Whether `card`, just proposed (or a draft the user said to send, `confirmed_draft`), goes
    at once: what lets it go (`Allowed`), or what Auto Review says in its place (a block, the card
    it keeps or makes); None when it waits for the user. A card reaching people goes as the send
    policy decides (`sends.goes_now`), any other as the edit policy does (`edits.waits`)."""
    if context.task is None:
        return None
    goes = sends.goes_now(card, context, confirmed_draft=confirmed_draft)
    if goes is False or (goes is None and edits.waits(card.kind, card.payload, context)):
        return None
    return await auto_review_gate.as_its_card_runs(card, context)


async def _goes_at_once(card: Card, context: ToolContext) -> GoesNow | Review | None:
    """`at_once`, under the task's authority: the card goes now with the guard its receipt runs
    under, or is refused when that authority changed. None also for a card of another kind than
    a tool's own when no providers can carry it out."""
    allowed = await at_once(card, context)
    if not isinstance(allowed, Allowed):
        return allowed
    if sends.changed_draft_needs_review(card, context, allowed):
        return Refused.because(_CHANGED_DRAFT, withdraws=Withdraws(card, unseen=True))
    task = context.task
    assert task is not None

    def guard() -> None:
        if not tasks.owned(context.database, task, now=context.clock().timestamp()):
            raise AuthorityChanged("This task no longer owns its execution.")
        action_reviews.check(context.database, card.id, now=context.clock().timestamp())
        if context.authority_guard:
            context.authority_guard()

    try:
        guard()
    except AuthorityChanged as error:
        return Refused.because(str(error))
    if card.kind != "tool.action" and not isinstance(context.providers, Providers):
        return None
    return GoesNow(card, allowed, guard)


def _site_send_waits(card: Card, context: ToolContext) -> WaitsInParentChat | Withheld:
    """A computerUse Subagent's website send that didn't go now. One the floor keeps (it pays,
    buys, deletes or changes access) waits on its card in the parent's chat, where the user is, and
    Approve presses it in the parent's browser. Any other is let go, Grok Bot's way: the Subagent
    reports it, Atlas asks the user in chat, and on their yes continues it to press it."""
    assert context.task is not None
    if not site_send_clear(card.payload):
        owner = tasks.browser_owner(context.database, context.task)
        output = json.dumps(
            {
                "waiting": True,
                "message": f"{card.summary} waits on its card in the user's chat: Atlas presses "
                "it there once they approve. Report Status: blocked, waiting on the user's "
                "approval of it, and stop.",
            },
            ensure_ascii=False,
        )
        return WaitsInParentChat(output, card, owner.session_id)
    draft = {"kind": card.kind, "account": card.account, "payload": card.payload}
    output = json.dumps(
        {"not_run": True, "draft": draft, "message": _NOT_PRESSED}, ensure_ascii=False
    )
    return Withheld(output, withdraws=Withdraws(card))
