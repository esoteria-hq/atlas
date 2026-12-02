"""The edit policy of the action decision when a call's card is made: whether a card that reaches
nobody waits for the user's yes (`waits`) or runs at once within the request's checked scope. Only
known reversible edits are ordinary (`ordinary`); an action the user set to Always allow runs clear
of the floor, and an app change on Auto-review runs once Auto Review checks it
(`auto_review_gate.as_its_card_runs`). A card reaching people is the send policy's (`sends`)."""

from atlas.integrations import provider_catalogues
from atlas.tool_names import current_name
from atlas.tools.action_cards import RAW_REQUESTS
from atlas.tools.action_decision import levels
from atlas.tools.action_decision.floor import clear_of_floor
from atlas.tools.registry import JsonObject, ToolContext, effects


def ordinary(kind: str, payload: JsonObject) -> bool:
    """Only known reversible edits qualify; communication and protected effects (a change of
    who has access, a list put into a campaign), and edits that delete what a file holds
    (`provider_catalogues.destroys`), retain cards (formal/action_floor proves it)."""
    if kind == "tool.action":
        name = current_name(str(payload.get("tool")))
        args = payload.get("arguments", {})
        if provider := RAW_REQUESTS.get(name):
            method = provider_catalogues.methods(provider).get(args.get("method", ""))
            return bool(
                method
                and method.refused is None
                and (method.own or method.makes or method.edits)
                and not provider_catalogues.destroys(provider, method, args.get("body"))
            )
        declared = effects(name)
        return (
            declared.review == "card"
            and not declared.tells_people
            and not declared.access_change
            and not declared.emails_a_list
            and not declared.deletes(args)
            and not args.get("replace")
            and not (name == "EditMacFiles" and args.get("action") == "trash")
        )
    if kind == "calendar.change":
        return payload.get("action") in {"create", "update"} and payload.get("notify") is False
    return kind in {"crm.change", "notes.append"}


def waits(kind: str, payload: JsonObject, context: ToolContext) -> bool:
    """Whether a card of `kind` showing `payload` waits for the user's yes, rather than running at
    once within checked scope (`when_a_card_is_made`): an ordinary edit runs, and so does any card
    clear of the floor (`floor`) whose action the user set to Always allow, and an app change on
    Auto-review that Auto Review checks first."""
    if (
        levels.waits_on_its_card(context)
        or context.task is None
        or context.authorize is None
        or context.authority_guard is None
    ):
        return True
    # The user lets this action run with no review: only the floor keeps its card.
    if context.permission_level == "always_allow" and clear_of_floor(kind, payload):
        return False
    if _auto_reviewed_app_write(kind, payload, context):
        return False
    if not ordinary(kind, payload):
        return True
    # An ordinary edit Atlas's own work makes on Auto-review runs once Auto Review allows it, as
    # one the user asked for would, but only one Auto Review checks as its card runs: anything
    # else would run unchecked. Needs approval keeps its card.
    if (
        context.permission_level == "auto_review"
        and context.dispatched is not None
        and effects(context.dispatched.tool).auto_review == "when its card runs"
        and clear_of_floor(kind, payload)
    ):
        return False
    # Work Atlas started itself edits only the user's own things, and keeps their CRM current
    # (docs/adr/2026-10-15-atlas-edits-crm-records-without-a-card.md).
    its_own = (
        (kind == "notes.append" and payload.get("shared") is False)
        or (kind == "calendar.change" and payload.get("notify") is False)
        or kind == "crm.change"
    )
    return context.run.atlas_own and not its_own


def _auto_reviewed_app_write(kind: str, payload: JsonObject, context: ToolContext) -> bool:
    """Whether the card is a change in one of the user's apps or MCP servers (`RunAppAction`)
    on Auto-review, clear of the floor, that Auto Review checks before it runs at once
    (`auto_review_gate.as_its_card_runs`), told when Atlas started the work itself
    (`docs/adr/2026-11-01-atlas-own-actions-go-through-auto-review.md`). Compose only reads apps.
    With no reviewer in the run the review fails, and the change waits on its Auto Review card."""
    if (
        context.task is None
        or kind != "tool.action"
        or current_name(str(payload.get("tool"))) != "RunAppAction"
        or context.permission_level != "auto_review"
        or not clear_of_floor(kind, payload)
    ):
        return False
    return not context.run.in_compose
