"""Recover recorded tool outcomes without repeating an interrupted external operation."""

import hashlib
import json
import sqlite3

from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_config import whole_cloud_computer
from atlas.store import background_commands, financial, step_reconciliation, tasks
from atlas.store.db import transaction
from atlas.store.sessions import DisplayMetadata, Message, add_message
from atlas.store.waits import Wait
from atlas.tool_names import current_name

# Steps that only read the cloud computer's browser: cut off by a restart, they changed nothing
# anyone sees, so they are simply read again rather than asked about.
_READS_ONLY = frozenset(
    {"OpenUrl", "ReadPageElements", "ScrollPage", "GoBack", "ManageBrowserTabs"}
)


async def reconcile(
    database: sqlite3.Connection, task: tasks.Task, computer: CloudComputer | None, now: float
) -> Wait | None:
    """Return the remaining wait, or None once every interrupted step has a known outcome."""
    for call_id, name in step_reconciliation.pending_steps(database, task.id):
        result: dict[str, object] | None = None
        if task.toolset == "financial" and current_name(name) == "SubmitFinancialFindings":
            # The one step of money research that writes: its findings row says whether it did.
            result = _findings(database, task)
        elif name in _READS_ONLY or task.toolset == "financial":
            result = {"error": "A restart cut this off; it only reads the page, so read it again."}
        elif current_name(name) == "Task":
            result = _started(database, task, call_id)
        elif current_name(name) == "Shell" and (whole := whole_cloud_computer(computer)):
            command_id = hashlib.sha256(f"{task.id}\0{call_id}".encode()).hexdigest()
            try:
                answer = await whole.command_status(
                    command_id, Asker(task.session_id, task.trigger, task.id, task.epoch)
                )
            except CloudComputerError:
                return "reconciliation"
            if answer.get("status") == "running":
                return "command"
            if answer.get("status") == "unknown":
                return "reconciliation"
            # The run hears how it ended here, so its following tells it nothing again.
            background_commands.heard(database, command_id, answer)
            result = answer
        else:
            # A step that proposed a card: the card the task is bound to says how it ended.
            action = database.execute(
                "SELECT approvals.summary,approvals.status,approvals.problem FROM approvals "
                "JOIN action_reviews ON action_reviews.card_id=approvals.id "
                "WHERE action_reviews.task_id=? AND approvals.tool_call_id=?",
                (task.id, call_id),
            ).fetchone()
            if action and action[1] == "sent":
                result = {"message": f"Completed: {action[0]}"}
            elif action and action[1] == "failed":
                result = {"error": action[2]}
            elif action and action[1] == "dismissed":
                result = {"error": action[2] or f"The user dismissed it: {action[0]}"}
            elif action and action[1] == "pending":
                return "approval"
        if result is None:
            return "reconciliation"
        with transaction(database):
            if not tasks.same_execution(database, task):
                return "reconciliation"
            output = json.dumps(result)
            summary = str(
                result.get(
                    "message", result.get("output", result.get("error", "Recovered outcome"))
                )
            )[:200]
            add_message(
                database,
                task.session_id,
                Message(
                    "tool",
                    output,
                    tool_call_id=call_id,
                    tool_name=name,
                    display_metadata=DisplayMetadata(ok="error" not in result, summary=summary),
                ),
                now=now,
                task_id=task.id,
            )
            database.execute(
                "UPDATE task_steps SET status='completed',output=? WHERE task_id=? AND call_id=?",
                (output, task.id, call_id),
            )
    return None


def _findings(database: sqlite3.Connection, task: tasks.Task) -> dict[str, object]:
    """What a cut-off `SubmitFinancialFindings` did: recorded the findings, so the run hears
    what the tool says; or nothing, so it submits them again."""
    if financial.submitted(database, task.session_id):
        return {"assessed": True}
    return {
        "error": "A restart cut this off before the findings were recorded; nothing was "
        "recorded, so submit them again."
    }


def _started(database: sqlite3.Connection, task: tasks.Task, call_id: str) -> dict[str, object]:
    """What a `Task` a restart cut off (its wait, most likely) started: the Subagent,
    still at work, whose result comes as a message; or nothing, so it is started again."""
    child = tasks.delegated(database, task.id + ":" + call_id)
    if child is None:
        return {"error": "A restart cut this off before the Subagent started; start it again."}
    return {
        "subagent_id": child.id,
        "subagent_type": child.subagent_type or "executor",
        "description": child.description,
        "status": child.status,
        "note": "A restart cut the wait short; its result arrives as a message when it finishes.",
    }
