"""The run's way to the rep's connections (`atlas.connections`), from its ToolContext."""

from atlas.connections.reach import (
    NotConnected,
    Reach,
    Using,
    named_by,
    product_names,
    reach_for,
    reachable,
)
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.providers import Providers
from atlas.store import execution_cards, task_directions, tasks
from atlas.tools.registry import ToolContext


def using(context: ToolContext) -> Using:
    providers = context.providers if isinstance(context.providers, Providers) else Providers()
    computer = context.cloud_computer
    return Using(
        context.database,
        providers,
        context.clock,
        before_request=context.authority_guard,
        connection_ids=context.provider_connection_ids,
        stopped=context.stopped,
        waiting=context.waiting,
        cloud_computer=computer if isinstance(computer, CloudComputer) else None,
        user_said=_user_said(context),
    )


def _user_said(context: ToolContext) -> tuple[str, ...]:
    """The user's own directions for the run's work, oldest first, when they asked for it."""
    if context.task is None:
        return ()
    root = tasks.root(context.database, context.task)
    if execution_cards.origin(context.database, root.id).origin != "user_request":
        return ()
    directions = task_directions.user_directions(context.database, root, began_with_theirs=True)
    return tuple(direction.text for direction in directions)


def reachable_from(context: ToolContext, kind: str | None) -> list[Reach]:
    """The connections that do `kind` of work ("mail"); every one when `kind` is None."""
    return reachable(using(context), kind)


def reach_from(context: ToolContext, account: str | None, kind: str) -> Reach:
    """The connection for `account` that does `kind` of work (the only one when none is named).
    Raises NotConnected."""
    found = reach_for(using(context), account, kind)
    if context.action_connection_id not in (None, found.connection.id):
        raise NotConnected("The action's selected account changed. Prepare the action again.")
    return found


def selected_connection(context: ToolContext, kind: str, identifier: str | None) -> Reach:
    """Select the connection `identifier` names (its id, its line as a refusal lists it, or its
    account, `reach.named_by`), or the only eligible connection when none is named. Ambiguity never
    guesses, and neither does a name that matches none, though only one is connected: it may
    mean a workspace that isn't, so the refusal says to leave the name out to use the one there."""
    candidates = acting(context, reachable_from(context, kind))
    if not candidates:
        raise NotConnected(
            f"{product_names(kind)} isn't connected. Ask the user to connect it on the Connectors"
            " page."
        )
    selected = (
        [r for r in candidates if named_by(r, identifier, r.connection.id, listed(r))]
        if identifier
        else []
    )
    if len(selected) == 1 or (not identifier and len(candidates) == 1):
        return (selected or candidates)[0]
    connected = ", ".join(listed(reach) for reach in candidates)
    if identifier and not selected:
        go_on = " Leave connection out to use it." if len(candidates) == 1 else ""
        raise NotConnected(
            f"No {product_names(kind)} connection is {identifier}. Connected: {connected}.{go_on}"
        )
    raise NotConnected(
        f"Say which {product_names(kind)} connection to use by its id. Connected: {connected}"
    )


def listed(reach: Reach) -> str:
    """A connection as a refusal lists it: `account in workspace (connection id)`."""
    return f"{reach.connection.described} ({reach.connection.id})"


def acting(context: ToolContext, reaches: list[Reach]) -> list[Reach]:
    """Keep only the account whose action permission was checked, when resolving an action's
    destination. Source-file reads continue to use the run's full authorized connection scope."""
    selected = context.action_connection_id
    return reaches if selected is None else [r for r in reaches if r.connection.id == selected]
