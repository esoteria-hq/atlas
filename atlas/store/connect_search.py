"""An AskToConnect search: a call with a `query` finds an app and asks the user nothing."""

from collections.abc import Mapping

from atlas.store.question_steps import ASKED
from atlas.tool_names import old_names

_CONNECT_STEPS = ", ".join(f"'{name}'" for name in ("AskToConnect", *old_names("AskToConnect")))
ASKS_THE_USER = (
    f"({ASKED} OR name IN ({_CONNECT_STEPS}) AND CASE WHEN json_valid(arguments) THEN "
    "json_extract(arguments,'$.query') END IS NULL "
    "OR call_id IN (SELECT tool_call_id FROM connect_cards))"
)


def is_search(arguments: Mapping[str, object]) -> bool:
    return arguments.get("query") is not None
