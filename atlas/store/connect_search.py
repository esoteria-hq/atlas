"""An AskToConnect search: a call with a `query` finds an app and asks the user nothing. The one
definition the newest-ask reads (`connect_cards`, `notifications`) and the tool share."""

from collections.abc import Mapping

from atlas.store.question_steps import ASKED
from atlas.tool_names import old_names

# AskToConnect's step, under its name now or one it had before (`atlas.tool_names`).
_CONNECT_STEPS = ", ".join(f"'{name}'" for name in ("AskToConnect", *old_names("AskToConnect")))
# A task step that asks the user something: any question (`question_steps.ASKED`), an
# AskToConnect not searching, and any other call that put up a Connect card (a draft through an
# app that isn't connected, `tools.missing_app`).
ASKS_THE_USER = (
    f"({ASKED} OR name IN ({_CONNECT_STEPS}) AND CASE WHEN json_valid(arguments) THEN "
    "json_extract(arguments,'$.query') END IS NULL "
    "OR call_id IN (SELECT tool_call_id FROM connect_cards))"
)


def is_search(arguments: Mapping[str, object]) -> bool:
    """Whether AskToConnect's `arguments` search for an app rather than ask for a connector."""
    return arguments.get("query") is not None
