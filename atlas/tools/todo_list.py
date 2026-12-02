"""TodoWrite, in Grok Bot's shape: atomically merge into or replace the invoking Task's durable
to-do list; progress grants no authority. A call still in the old todo_list shape (`action`
read or update, `items` with `text`; `atlas.tool_names` renames `items`) reads or merges as
it did."""

import json
from dataclasses import asdict
from typing import cast

from atlas.store import task_todos, tasks
from atlas.tools import step_words
from atlas.tools.registry import InARun, JsonObject, Step, ToolContext, register, tool_error

_TOOL = "TodoWrite"
# The old shape's keys, still read: a stored session's model may write them.
_OLD_KEYS = {"action", "offset", "limit", "expected_revision"}


def todo_write(args: JsonObject, context: ToolContext) -> str:
    task = context.task
    if task is None or not tasks.owned(context.database, task, now=context.clock().timestamp()):
        return tool_error("Only the active owning Task can use its to-do list.")
    if set(args) - {"merge", "todos", *_OLD_KEYS}:
        return tool_error("Use only merge and todos.")
    try:
        if args.get("action") == "read":
            offset, limit = args.get("offset", 0), args.get("limit", 50)
            if type(offset) is not int or type(limit) is not int:
                return tool_error("Use integer offset and limit.")
            result = task_todos.page(context.database, task.id, offset=offset, limit=limit)
        else:
            merge = True if "action" in args else args.get("merge")
            if type(merge) is not bool:
                return tool_error(
                    "Give merge: true to change items by id, false to replace the whole list."
                )
            todos = args.get("todos")
            if not isinstance(todos, list) or any(
                not isinstance(todo, dict) for todo in cast(list[object], todos)
            ):
                return tool_error(
                    "Give todos as a list of items, each with id, content and status."
                )
            result = task_todos.update(
                context.database,
                task,
                [_record(cast(JsonObject, todo)) for todo in cast(list[object], todos)],
                task_todos.page(context.database, task.id).revision,
                context.instruction_revision,
                now=context.clock().timestamp(),
                replace=not merge,
            )
    except ValueError as error:
        return tool_error(str(error))
    return json.dumps({"message": "To-do list saved.", **asdict(result)}, ensure_ascii=False)


def _record(todo: JsonObject) -> dict[str, object]:
    """A todo as the store keeps it: its content as the item's text (`text` in the old shape)."""
    record: dict[str, object] = {
        key: value for key, value in todo.items() if key not in {"content", "text"}
    }
    record["text"] = todo.get("content", todo.get("text"))
    return record


register(
    _TOOL,
    {
        "description": (
            "Your task queue: the durable list of everything the user has asked for in this"
            " task, across all your parallel streams of work.\n\n"
            "When to use:\n"
            "- The moment a request arrives, record it as a todo before dispatching or starting"
            " it.\n"
            "- Update statuses in real time: in_progress when its work starts, completed the"
            " moment its result is delivered to the user, cancelled when the user drops it or"
            " changes their mind.\n"
            "- On every wake (a user message or a finished background task), reconcile the list"
            " first: what's running, what landed, what to dispatch next.\n\n"
            "States and parallelism:\n"
            "- pending: not yet started. in_progress: actively being worked, by you or a"
            " background worker. blocked: waiting on something only the user or someone else"
            " can give. completed: result delivered to the user. cancelled: no longer needed.\n"
            "- SEVERAL todos are normally in_progress at once, one per independent stream"
            " running in parallel (each dispatched worker, plus at most one thing you are doing"
            " inline). Never serialize independent streams just to keep a single one"
            " in_progress.\n"
            "- Keep the list current rather than perfect: cancel stale items instead of leaving"
            " them pending, and prune long-finished ones when the list gets noisy.\n\n"
            "Skip it for purely conversational replies and trivial one-step lookups you answer"
            " inline immediately. Check actual results before marking completed, and explain"
            " reopening completed or cancelled work in its note. The user reads each item: write"
            " it for them, never naming a tool. A list grants no permission and is not proof of"
            " completion; it holds at most 200 items. Returns the list as saved; the task note"
            " shows its active items on every turn."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "merge": {
                    "type": "boolean",
                    "description": "Required. Whether to merge the todos with the existing todos."
                    " If true, the todos will be merged into the existing todos based on the id"
                    " field. If false, the new todos will replace the existing todos.",
                },
                "todos": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 50,
                    "description": "Required. Array of TODO items to update or create.",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "id": {
                                "type": "string",
                                "maxLength": 64,
                                "description": "Unique identifier for the TODO item",
                            },
                            "content": {
                                "type": "string",
                                "maxLength": 300,
                                "description": "The description/content of the todo item",
                            },
                            "status": {
                                "type": "string",
                                "enum": list(task_todos.STATUSES),
                                "description": "The current status of the TODO item",
                            },
                            "note": {
                                "type": "string",
                                "maxLength": 1000,
                                "description": "Why a completed or cancelled item is reopened"
                                " or changed, or what holds a blocked one up; required when"
                                " reopening.",
                            },
                        },
                        "required": ["id", "content", "status"],
                    },
                },
            },
            "required": ["todos", "merge"],
        },
    },
    todo_write,
    namespace="atlas",
    step=Step(("update", "the to-do list"), about=step_words.todos),
    in_a_run=InARun(progress=True, keeps_records=True),
)
