"""Describe selected-account API outcomes and retain oversized provider answers for the task."""

import json
from typing import Any

from atlas.apps import App
from atlas.connections.reach import Reach
from atlas.store import prospect_imports
from atlas.tools.app_rules import Runs
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.saved import answered

ANSWER_CHARS = 30_000


def called(
    context: ToolContext, reach: Reach, app: App, action_id: str, runs: Runs, answer: Any
) -> str:
    """What a call that ran gives the model: what was done, where, and the app's answer (its
    start and end when it is long, kept whole for the task)."""
    done = "Called" if runs == "reads" else "Done:"
    if app.id in {"twilio", "whatsapp_business"} and action_id.startswith("send_"):
        done = "Accepted by the provider; delivery is not yet verified:"
    result: JsonObject = {
        "message": f"{done} {action_id} in {app.name} ({account(reach)}).",
        "source": {
            "provider": app.id,
            "connection_id": reach.connection.id,
            "account": account(reach),
            "action": action_id,
            "observed_at": context.clock().isoformat(),
        },
    }
    if context.run_state.task and len(json.dumps(answer, ensure_ascii=False)) > ANSWER_CHARS:
        prospect_imports.retain(
            context.database, context.run_state.task.id, context.run_state.tool_call_id, answer
        )
    result |= answered(context, f"{app.name} {action_id}", answer, ANSWER_CHARS)
    if "response_cut" in result:
        result["message"] = (
            "The answer is long: its start and end are here. Ask for less when that's all you"
            " need: a smaller limit, a narrower search."
        )
    return json.dumps(result, ensure_ascii=False)


def account(reach: Reach) -> str:
    """The connection as the model reads it: its account, else its name."""
    return reach.account or reach.connection.name or reach.connection.described
