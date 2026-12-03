"""The action decision before a call runs (`decide_call`): given the concrete call and the context
dispatch carries (the run, the user's settings and the turn's state in its database), whether it
runs now and what let it go, waits on its card, repeats a card it already has, is refused, or is
left to its Open item's check. Its rules, in the order they apply:

1. financial research's fence, and the engine's read evidence for its scope check;
2. the campaign boundary (`campaign_boundary.refusal`), a write-up that may not change the CRM
   (`write_up_crm.refusal`), any call naming a path in a coding job's folder
   (`coding_job_folders`), a call reaching the user's money apps in the hourly Round's work
   (`unasked_money.refusal`), and a share of a file where no gateway serves the profile, so its
   link would open for nobody else (`file_shares.refusal`);
3. the user's permission level (`levels`, `permission_gate.apply_level`): Off refuses, and the
   call is bound to the account it was found in; then a call the user denied on its Auto Review
   card this turn (`auto_review_gate.denied`) and the pending-approval lock (`locked`);
4. asking first to use an app on the user's Mac (`mac_app_permission.asked`);
5. a repeat of a card the task already has (`action_reviews.repeat`);
6. the scope check, on the live evidence of what the call acts on
   (`action_context.with_live_evidence`, `scope.within_scope`);
7. held for review, or Needs approval on a tool that makes no card: its card is prepared;
8. Auto Review as the call runs, under the floor's command checks
   (`auto_review_gate.as_it_runs`)."""

import json

from atlas.store import action_reviews
from atlas.store.reviewed_calls import LetGo
from atlas.tools import (
    action_context,
    auto_review_gate,
    campaign_boundary,
    coding_job_folders,
    file_shares,
    mac_app_permission,
    research_authority,
    tool_effects,
    unasked_money,
    write_up_crm,
)
from atlas.tools.action_decision import levels, scope
from atlas.tools.action_decision.decision import CallDecision, Held, Refused, Repeats, RunsNow
from atlas.tools.tool_context import JsonObject, ToolContext
from atlas.tools.tool_outcome import ToolOutcome, tool_error

# Why a call can't run while no permission-level gate is installed.
NO_LEVEL_CHECK = "No permission-level check is connected."
# Why a call held for its card can't be held with no one to prepare that card.
NO_PREPARER = "No action-review preparer is connected."


async def decide_call(name: str, parsed: JsonObject, context: ToolContext) -> CallDecision:
    """The one decision on the call of `name` with `parsed` (its arguments as its tool takes
    them) in `context`, before it runs. It may make or keep a card (an Auto Review card, the
    floor's, a Mac app's) and record a block; it never runs the call. Raises what financial
    research's fence raises (`AuthorityChanged`), which dispatch reports as a failed call."""
    context, financial_read = research_authority.financial_read_context(name, parsed, context)
    if reason := campaign_boundary.refusal(name, parsed, context):
        return Refused.because(reason)
    if reason := write_up_crm.refusal(name, parsed, context):
        return Refused.because(reason)
    if reason := coding_job_folders.refusal(name, parsed, context.offered):
        return Refused.because(reason)
    if reason := unasked_money.refusal(name, parsed, context):
        return Refused.because(reason)
    if reason := file_shares.refusal(name):
        return Refused.because(reason)
    permitted = await _permitted(name, parsed, context)
    if isinstance(permitted, str):
        return Refused(permitted)
    context = permitted
    # An app on the user's Mac is asked for before anything is done in it, Auto Review after.
    if (asking := mac_app_permission.asked(name, parsed, context)) is not None:
        return asking
    if (
        context.task
        and not context.run.decided_card
        and (
            status := action_reviews.repeat(
                context.database, context.task, name, json.dumps(parsed)
            )
        )
    ):
        return Repeats(status)
    if context.task is not None and (tool_effects.scope_checked(name, parsed) or financial_read):
        inspected = await action_context.with_live_evidence(name, parsed, context)
        if isinstance(inspected, str):
            return Refused.because(inspected)
        checked = await scope.within_scope(name, parsed, inspected)
        if isinstance(checked, str):
            return Refused.because(checked)
        context = checked
    if not context.run.decided_card and (
        tool_effects.held_for_review(name, parsed, context)
        # Needs approval on a tool that makes no card of its own: the call itself waits.
        or (levels.needs_approval(context) and not tool_effects.makes_cards(name))
    ):
        if context.prepare_review is None:
            return Refused.because(NO_PREPARER)
        return Held(context)
    let_go = await auto_review_gate.as_it_runs(name, parsed, context)
    if let_go is None or isinstance(let_go, LetGo):
        return RunsNow(context, let_go)
    return let_go


async def _permitted(name: str, parsed: JsonObject, context: ToolContext) -> ToolContext | str:
    """The call's context carrying the user's permission level and bound to its account, or the
    refusal the model reads: no level gate, an account that can't be selected (its ordinary
    result), the action switched off, denied on its card this turn, or locked behind another
    card of the turn."""
    gate = levels.installed()
    if gate is None:
        # Never run a call as though the user had set no levels.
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
