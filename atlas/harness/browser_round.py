"""Browser input planned before an earlier input must be reconsidered by the model."""

import json
from typing import cast

from atlas.browser_state import page_inputs


def changes_page(name: str, arguments: str) -> bool:
    if name != "ManageBrowserTabs":
        return name in page_inputs() or name == "ProposeElementClick"
    try:
        asked = json.loads(arguments)
    except (ValueError, TypeError):
        return True
    return not isinstance(asked, dict) or cast(dict[str, object], asked).get("action") != "list"


REPLAN = (
    "This browser input was not run: an earlier browser action consumed its observation. "
    "Inspect the returned page, observe again if needed, and replan the next input "
    "in a new response."
)
