"""An AskToConnect search: a call with a `query` finds an app and asks the user nothing."""

from collections.abc import Mapping

from atlas.store.question_steps import ASKED
from atlas.tool_names import old_names

_CONNECT_STEPS = ", ".join(f"'{name}'" for name in ("AskToConnect", *old_names("AskToConnect")))
_ASKS_TO_CONNECT = (
    f"(name IN ({_CONNECT_STEPS}) AND CASE WHEN json_valid(arguments) THEN "
    "json_extract(arguments,'$.query') END IS NULL)"
)
_PUT_UP_A_CONNECT_CARD = "call_id IN (SELECT tool_call_id FROM connect_cards)"
_PUT_UP_A_MODEL_SETUP_CARD = "call_id IN (SELECT tool_call_id FROM model_setup_cards)"
ASKS_THE_USER = (
    f"({ASKED} OR {_ASKS_TO_CONNECT} OR {_PUT_UP_A_CONNECT_CARD} OR {_PUT_UP_A_MODEL_SETUP_CARD})"
)

_CARD_TOOLS = (
    "RequestUserForm",
    *old_names("RequestUserForm"),
    "FillVaultLogin",
    *old_names("FillVaultLogin"),
    "RequestSecret",
    *old_names("RequestSecret"),
    "RequestOnePasswordLogins",
    *old_names("RequestOnePasswordLogins"),
)
_ASKS_ON_A_CARD = f"name IN ({', '.join(f'{name!r}' for name in _CARD_TOOLS)})"
ASKS_A_CARD = f"({ASKS_THE_USER} OR {_ASKS_ON_A_CARD})"


def is_search(arguments: Mapping[str, object]) -> bool:
    return arguments.get("query") is not None
