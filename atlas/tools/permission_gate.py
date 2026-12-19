"""The user's permission level for the account's action a call is, as
the action decision applies it before the call runs (`action_decision.levels`): Off refuses, Needs
approval keeps the call on its card, Always allow lets a card's change run with no review where the
floor allows (`action_decision.floor`), and Auto-review leaves the call to Auto Review
(`auto_review_gate`), which checks it where it would run with no card. The floor applies on top of
every level; a call of no account's action, or of one that only reads, keeps only its toggle."""

from dataclasses import replace

from atlas.store import permission_levels
from atlas.store.connections import find_connection
from atlas.tools.action_decision.levels import gate_levels
from atlas.tools.call_targets import CallAction, ConnectorAction
from atlas.tools.connected import reachable_from
from atlas.tools.connector_actions import call_actions
from atlas.tools.registry import (
    JsonObject,
    ToolContext,
    ToolOutcome,
    row_of,
    tool_error,
)


async def apply_level(
    name: str, parsed: JsonObject, context: ToolContext
) -> ToolContext | ToolOutcome | str:
    """`context` carrying the level the call runs at (`permission_level`), with Needs approval
    asking for its card (`review_required`); or, for an action the user switched off, why not, for
    the model. Selection failures keep their ordinary tool result; only Off returns a permission
    refusal."""
    found_actions = await call_actions(name, parsed, context)
    if isinstance(found_actions, str):
        return ToolOutcome(tool_error(found_actions), ok=False, summary=found_actions)
    if not found_actions:
        return context
    if not found_actions[0].action.leveled:
        return _reading(found_actions, context)
    return for_connection(name, found_actions[0], context)


def for_connection(name: str, found: CallAction, context: ToolContext) -> ToolContext | str:
    """Apply a resolved account's action permission and bind the call to that account among its
    service's connections, with what its target found there (`call_targets.Target.of`), so the
    handler acts through that account and never searches for another."""
    kept = permission_levels.permission(context.database, found.connection_id, found.action.id)
    if not kept.enabled:
        return switched_off(found, context)
    if not found.action.leveled:
        if found.kept is None:
            return context
        return replace(
            context,
            action=replace(
                context.action, action_connection_id=found.connection_id, target=found.kept
            ),
        )
    bound = replace(
        context,
        action=replace(context.action, action_connection_id=found.connection_id, target=found.kept),
    )
    if context.run.decided_card:
        return bound
    return replace(
        bound,
        action=replace(
            bound.action,
            permission_level=kept.level,
            review_required=context.action.review_required or kept.level == "needs_approval",
        ),
    )


def payment_permission(connection_id: str, context: ToolContext) -> ToolContext | str:
    """Check the account the chosen payment method belongs to before asking for payment."""
    label, effect = row_of("RequestCardPurchase") or ("Buy and pay", "spends")
    return for_connection(
        "RequestCardPurchase",
        CallAction(connection_id, ConnectorAction("RequestCardPurchase", label, effect)),
        context,
    )


def _reading(actions: list[CallAction], context: ToolContext) -> ToolContext | str:
    disabled = {
        action.connection_id
        for action in actions
        if not permission_levels.permission(
            context.database, action.connection_id, action.action.id
        ).enabled
    }
    if not disabled:
        if len(actions) == 1 and actions[0].kept is not None:
            return replace(
                context,
                action=replace(
                    context.action,
                    action_connection_id=actions[0].connection_id,
                    target=actions[0].kept,
                ),
            )
        return context
    if len(disabled) == len(actions):
        return switched_off(actions[0], context)
    allowed = {reach.connection.id for reach in reachable_from(context, None)} - disabled
    return replace(
        context, action=replace(context.action, provider_connection_ids=frozenset(allowed))
    )


def switched_off(found: CallAction, context: ToolContext) -> str:
    connection = find_connection(context.database, found.connection_id)
    account = "this account" if connection is None else connection.described
    return (
        f"The user switched {found.action.label!r} off for {account} on the Connectors page, so"
        " Atlas can't do it. Nothing was done. Tell them, and that they can switch it back on"
        " there."
    )


gate_levels(apply_level)
