"""A card of work nobody asked for (a Wake-up, an Open item's check) hands the user nothing to do
by hand: what needs them is a card with its button, a draft or an approval for an action Atlas
prepared, the Connect card for a missing connection, a question for a decision only they can make
(docs/adr/2026-11-16-a-card-of-work-nobody-asked-for-hands-back-nothing.md). Live 2026-11-15 every
Your move line such work wrote handed work back ("close it in Linear or add a Done state first",
"connect GitHub and I'll hand it to a coding job"), so `PublishResultCard` refuses a card with
one, and words asking the user to connect an app that isn't connected, for the run to write it
again (`refusal`). A routine's run, which the user asked for, keeps its Your move line."""

import re

from atlas.store import connections
from atlas.tools.registry import JsonObject, ToolContext, connectable

NO_MOVE_BY_HAND = (
    "Work nobody asked for hands the user nothing to do by hand, so leave out your_move. What "
    "you have a tool for, do it now: a change that needs their yes becomes that action's own "
    "card. When a missing connection stops the work, publish with stuck_reason, stuck_fix "
    "connect and its connector; when only the user's decision can settle it, ask it with "
    "AskUserQuestion. Anything else they should know goes in text, as what you found."
)


def refusal(args: JsonObject, context: ToolContext) -> str | None:
    """Why a card that isn't stuck can't go to the user as written, in words for the model: a
    Your move line, or words asking to connect an app, on work nobody asked for. None when it can,
    and always for work someone asked for."""
    if not context.run.root_kind.nobody_asked:
        return None
    your_move = args.get("your_move")
    if isinstance(your_move, str) and your_move.strip():
        return NO_MOVE_BY_HAND
    asked = _asks_to_connect(context, str(args.get("text") or ""))
    if asked is None:
        return None
    provider, name = asked
    if connectable(context, provider) is False:
        return (
            f"This Atlas can't connect {name} yet, so don't ask the user to: leave the ask out "
            "and say what you got done."
        )
    return (
        f"A missing connection is its Connect card, never words on a card: publish with "
        f"stuck_reason (one sentence naming {name}: what connecting it lets you finish), "
        f"stuck_fix connect and connector {provider}. When no connection would carry the work "
        "on, leave the ask out and say what you got done."
    )


def _asks_to_connect(context: ToolContext, words: str) -> tuple[str, str] | None:
    """The app, by its id and name, that `words` ask the user to connect while no account of it is
    connected; None when they ask for none."""
    connected = {
        each.provider
        for each in connections.list_connections(context.database)
        if each.state == "connected"
    }
    for provider, name in connections.PROVIDER_NAMES.items():
        if provider in connected:
            continue
        pattern = rf"\b(?:re)?connect(?:s|ed|ing)?\s+(?:your\s+|the\s+|a\s+)?{re.escape(name)}\b"
        if re.search(pattern, words, re.IGNORECASE):
            return provider, name
    return None
