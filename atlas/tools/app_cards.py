"""Exact app-action receipts for connected-tool credit use and outbound launches.

An action that spends the rep's credits prepares a cost receipt (`credits.spend`, its work an
app action); scoped requested lookup, enrichment and research may execute through that receipt.
An action that starts a campaign or sequence, or adds people to one that is sending, prepares a
launch card (`app.launch`) that always waits for the rep's exact review click. A cost card
holds the exact call, its estimate from the app's sheet (`app_rules.cost`), or what it costs in the
app's words where no one figure says it, and the rep's balance from the app's free balance read; a
launch card the exact call, the campaign it names and how many people it adds
(`app_rules.launched`). `atlas.approvals` runs that call once on Approve. And what an action that
spends credits costs, in words for the model."""

import json

from atlas.approvals import app_spends, approvals, cost_cards
from atlas.approvals.app_launches import exclusion_problem
from atlas.approvals.spent import credits
from atlas.apps import App, LaunchAction
from atlas.connections.app_credits import as_of_last_approved, credits_left
from atlas.connections.reach import Reach
from atlas.store import card_headings, read_names
from atlas.tools.app_rules import Cost, cost, launched
from atlas.tools.proposed_cards import ProposedCard, proposes
from atlas.tools.registry import JsonObject, ToolContext, tool_error


async def propose_spend(
    context: ToolContext, reach: Reach, app: App, action: str, arguments: JsonObject
) -> str:
    """A cost card for calling `action` of `app` with `arguments` through `reach`, as the tool's
    answer; or, when the app says the rep has fewer credits left than it surely costs, no card
    and why, in words. An "up to" estimate over the balance still proposes the card, with a
    warning: the app may charge less, or nothing."""
    estimate = cost(app, action, arguments)
    balance = await credits_left(reach, app, action)
    in_words = _in_words(app, action)
    estimated = _estimate_words(app, estimate, in_words)
    if (
        balance is not None
        and estimate.credits is not None
        and not estimate.up_to
        and estimate.credits > balance
    ):
        return json.dumps(
            {
                "balance": balance,
                "message": f"{app.name} says the user has {credits(balance)} credits left, and"
                f" {action} costs {estimated}, so no card was proposed: the user can get more in"
                f" {app.name} or wait until those credits renew.",
            },
            ensure_ascii=False,
        )
    payload: JsonObject = {
        "app": app.name,
        "app_id": app.id,
        "action": action,
        "work": app_spends.WORK,
        "arguments": arguments,
        "estimated_credits": estimate.credits,
        "up_to": estimate.up_to,
        "balance": balance,
    }
    if balance is not None and as_of_last_approved(app, action):
        payload["balance_as_of_last_approved"] = True
    if in_words is not None:
        payload["cost_in_words"] = in_words
    card = approvals.propose(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        reach=reach,
        kind="credits.spend",
        payload=payload,
        summary=f"Run {action} in {app.name}",
        now=context.clock().timestamp(),
    )
    has = (
        f"{app.name} didn't say how many the user has"
        if balance is None
        else f"the user has {credits(balance)}"
    )
    result: JsonObject = {
        "approval_id": card.id,
        "message": (
            f"Proposed: running {action} in {app.name} ({estimated}; {has}) is waiting for the"
            f" user's approval in Atlas. No credits have been spent. What {app.name} answers"
            " reaches you with the user's next message once they approve."
        ),
    }
    if warnings := cost_cards.warnings(payload):
        result["warnings"] = warnings
    return proposes(ProposedCard(card.id), json.dumps(result, ensure_ascii=False))


def propose_launch(
    context: ToolContext,
    reach: Reach,
    app: App,
    launch: LaunchAction,
    arguments: JsonObject,
    *,
    looked_up: str = "",
) -> str:
    """A launch card for calling `launch` of `app` with `arguments` through `reach`, as the
    tool's answer. `looked_up` is the campaign's name its app's read gave, "" for none."""
    starts = launched(launch, arguments)
    # The campaign by its name, as the work read it, else as its app's read gave it; its id
    # stays in the exact call.
    names = (
        read_names.names_read(context.database, context.task.id, {starts.campaign})
        if context.task and starts.campaign
        else {}
    )
    if starts.campaign and looked_up and starts.campaign not in names:
        names[starts.campaign] = looked_up
    payload: JsonObject = {
        "app": app.name,
        "app_id": app.id,
        "action": launch.action,
        "arguments": arguments,
        "called": starts.called,
        "campaign": starts.campaign,
        "people": starts.people,
        "names": names,
    }
    # Checked again at Approve; refused now so the rep is never offered a launch that can't go.
    if problem := exclusion_problem(payload, context.database):
        return tool_error(problem)
    summary = f"Run {card_headings.action_words(launch.action)} in {app.name}"
    card = approvals.propose(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        reach=reach,
        kind="app.launch",
        payload=payload,
        summary=summary if starts.people is None else f"{summary} for {_people(starts.people)}",
        now=context.clock().timestamp(),
    )
    which = (
        f"no {starts.called} named"
        if starts.campaign is None
        else f"{starts.called} {names.get(starts.campaign, starts.campaign)}"
    )
    who = "everyone in it" if starts.people is None else _people(starts.people)
    said = json.dumps(
        {
            "approval_id": card.id,
            "message": (
                f"Proposed: running {launch.action} in {app.name} ({which}, {who}) is waiting for"
                " the user's approval in Atlas, since its people get emails at once. Nothing has"
                f" been sent. What {app.name} answers reaches you with the user's next message"
                " once they approve."
            ),
        },
        ensure_ascii=False,
    )
    return proposes(ProposedCard(card.id), said)


def costs(app: App, action: str) -> str:
    """What calling `action` of `app` costs, as its sheet says, in words for the model."""
    listed = next((spends for spends in app.credits if spends.action == action), None)
    if listed is not None and listed.in_words is not None:
        return f"no one figure: {listed.in_words}"
    if listed is None or listed.credits_per_item is None:
        return "unknown: Atlas has no figure for it"
    if listed.asked_for is not None:
        priced = ", ".join(
            f"{name} {_credits(more)}" for name, more in listed.asked_for.credits.items()
        )
        each = (
            f"for each one of {listed.items}, what its {listed.asked_for.argument} ask for:"
            f" {priced} ({_credits(listed.credits_per_item)} asking for none of them)"
        )
        return f"{each}{_only_on_result(app) if listed.only_on_result else ''}"
    each = _credits(listed.credits_per_item)
    by_cost: dict[float, list[str]] = {}
    for argument, more in listed.costlier_when.items():
        by_cost.setdefault(more, []).append(argument)
    if by_cost:
        costlier = "; ".join(
            f"{credits(more)} with {' or '.join(a)}" for more, a in by_cost.items()
        )
        each += f" ({costlier})"
    if listed.items is not None:
        many = listed.items_per_charge
        each += (
            f" for each {f'{many} (or part of {many})' if many > 1 else 'one'} of {listed.items}"
        )
    return f"{each}{_only_on_result(app) if listed.only_on_result else ''}"


def _in_words(app: App, action: str) -> str | None:
    """What `action` costs in the app's words, where its sheet says it so."""
    return next((s.in_words for s in app.credits if s.action == action), None)


def _estimate_words(app: App, estimate: Cost, in_words: str | None) -> str:
    if estimate.credits is None and in_words is not None:
        return f"its cost no one figure: {in_words}"
    if estimate.credits is None:
        return "its cost unknown: Atlas has no figure for it"
    if estimate.up_to:
        return f"up to {_credits(estimate.credits)}{_only_on_result(app)}"
    return _credits(estimate.credits)


def _credits(amount: float) -> str:
    return f"{credits(amount)} credit{'' if amount == 1 else 's'}"


def _only_on_result(app: App) -> str:
    return f", only when {app.name} finds something"


def _people(count: int) -> str:
    return "1 person" if count == 1 else f"{count:,} people"
