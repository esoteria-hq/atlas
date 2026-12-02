"""The connector action a durable card commits, fenced against its current Off permission."""

import sqlite3
from collections.abc import Callable
from typing import cast

from atlas.authority import AuthorityChanged
from atlas.card_kinds import facts
from atlas.store import permission_levels
from atlas.store.approvals import Card, JsonObject, find_card
from atlas.store.connections import find_connection
from atlas.tool_names import current_name

_CREDIT_ACTIONS = {"apollo.emails": "FindApolloEmails", "clay.research": "RunClayResearch"}


def check(database: sqlite3.Connection, card: Card) -> None:
    """Refuse a card's action when its connected account has that action Off. Missing permission
    rows retain the default. Device and Atlas-owned cards have no connector action to switch off.
    Raises AuthorityChanged before anything is dispatched."""
    if card.connection_id is None or find_connection(database, card.connection_id) is None:
        return
    action = _action(card)
    if (
        action is not None
        and not permission_levels.permission(database, card.connection_id, action).enabled
    ):
        raise AuthorityChanged(
            f"The user switched this action off for {card.account} on the Connectors page. "
            "Atlas cannot continue this action while it is off."
        )


def check_card(database: sqlite3.Connection, card_id: str) -> None:
    """Check the connector permission of a retained card, when the card still exists."""
    if card := find_card(database, card_id):
        check(database, card)


def guard(
    database: sqlite3.Connection, card: Card, before_request: Callable[[], None] | None
) -> Callable[[], None]:
    """Compose the caller's authority check with current connector permission for every request,
    including a provider retry after an await."""

    def checked() -> None:
        if before_request:
            before_request()
        check(database, card)

    return checked


def action_of(card: Card) -> str | None:
    """The connector action `card` commits (its permission level's), None when it names none."""
    return _action(card)


def _action(card: Card) -> str | None:
    payload = card.payload
    if card.kind == "app.launch" or (
        card.kind == "credits.spend" and payload.get("work") == "app.action"
    ):
        action = payload.get("action")
        return action if isinstance(action, str) else None
    if card.kind == "credits.spend":
        return _CREDIT_ACTIONS.get(str(payload.get("work") or ""))
    if card.kind in {"tool.action", "auto_review.action"}:
        tool = payload.get("tool")
        if tool == "RunAppAction":
            arguments = payload.get("arguments")
            action = (
                cast(JsonObject, arguments).get("action") if isinstance(arguments, dict) else None
            )
            return action if isinstance(action, str) else None
        # A card made before its tool was renamed names it by its old name (`atlas.tool_names`).
        return current_name(tool) if isinstance(tool, str) else None
    return facts(card.kind).permission_tool
