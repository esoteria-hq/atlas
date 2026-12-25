"""The action decision before a call runs (`decide_call`)."""

import json

from atlas.store import action_reviews, emergency_stop
from atlas.store.reviewed_calls import LetGo
from atlas.tools import (
    action_context,
    auto_review_gate,
    campaign_boundary,
    coding_job_folders,
    compose_control,
    file_shares,
    mac_app_permission,
    research_authority,
    screen_lease,
    tool_effects,
    unasked_money,
    write_up_crm,
)
from atlas.tools.action_decision import levels, scope
from atlas.tools.action_decision.decision import CallDecision, Held, Refused, Repeats, RunsNow
from atlas.tools.tool_context import JsonObject, ToolContext
from atlas.tools.tool_outcome import ToolOutcome, tool_error

NO_LEVEL_CHECK = "No permission-level check is connected."
NO_PREPARER = "No action-review preparer is connected."


async def decide_call(name: str, parsed: JsonObject, context: ToolContext) -> CallDecision:
    """The one decision on the call of `name` with `parsed` (its arguments as its tool takes them)
    in `context`, before it runs. Raises what financial research's fence raises
    (`AuthorityChanged`), which dispatch reports as a failed call. It may make or keep a card (an
    Auto Review card, the floor's, a Mac app's) and record a block; it never runs the call."""
    if reason := emergency_stop.refusal_message(context.database):
        return Refused.because(reason)
    if name in compose_control.withheld(context):
        return Refused.because(
            "This press cannot use that computer. Ask the user to check Apps or Full-screen "
            "control on this Mac, then press again on the window they want to use.",
            category="switched_off",
        )
    context, financial_read = research_authority.financial_read_context(name, parsed, context)
    if reason := campaign_boundary.refusal(name, parsed, context):
        return Refused.because(reason)
    if reason := write_up_crm.refusal(name, parsed, context):
        return Refused.because(reason)
    if reason := coding_job_folders.refusal(name, parsed, context.catalog.offered):
        return Refused.because(reason)
    if reason := unasked_money.refusal(name, parsed, context):
        return Refused.because(reason)
    if reason := file_shares.refusal(name):
        return Refused.because(reason)
    permitted = await _permitted(name, parsed, context)
    if isinstance(permitted, str):
        return Refused(permitted)
    context = permitted
    if (asking := mac_app_permission.asked(name, parsed, context)) is not None:
        return asking
    if (asking_screen := screen_lease.asked(name, parsed, context)) is not None:
        return asking_screen
    if (
        context.run_state.task
        and not context.run.decided_card
        and not (tool_effects.read_only_call(name, parsed) and not levels.needs_approval(context))
        and (
            status := action_reviews.repeat(
                context.database, context.run_state.task, name, json.dumps(parsed)
            )
        )
    ):
        return Repeats(status)
    if context.run_state.task is not None and (
        tool_effects.scope_checked(name, parsed) or financial_read
    ):
        inspected = await action_context.with_live_evidence(name, parsed, context)
        if isinstance(inspected, str):
            return Refused.because(inspected)
        checked = await scope.within_scope(name, parsed, inspected)
        if isinstance(checked, str):
            return Refused.because(checked)
        context = checked
    if not context.run.decided_card and (
        tool_effects.held_for_review(name, parsed, context)
        or (levels.needs_approval(context) and not tool_effects.makes_cards(name))
    ):
        if context.decision.prepare_review is None:
            return Refused.because(NO_PREPARER)
        return Held(context)
    let_go = await auto_review_gate.as_it_runs(name, parsed, context)
    if let_go is None or isinstance(let_go, LetGo):
        return RunsNow(context, let_go)
    return let_go


async def _permitted(name: str, parsed: JsonObject, context: ToolContext) -> ToolContext | str:
    gate = levels.installed()
    if gate is None:
        return tool_error(NO_LEVEL_CHECK)
    leveled = await gate(name, parsed, context)
    if isinstance(leveled, ToolOutcome):
        return leveled.output
    if isinstance(leveled, str):
        return tool_error(leveled, category="switched_off")
    if reason := auto_review_gate.denied(name, parsed, leveled):
        return tool_error(reason, category="denied")
    if reason := auto_review_gate.locked(name, parsed, leveled):
        return tool_error(reason, category="waiting")
    return leveled
