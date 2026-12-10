"""Recorded tool steps of a task: reading stored step rows and completed skill loads."""

import json
import sqlite3
from typing import Any, cast

from atlas.tool_names import old_names


def read_skill(database: sqlite3.Connection, task_id: str, name: str) -> bool:
    """Whether the task's run loaded the skill `name` with Skill (under its name now or an old
    one, `atlas.tool_names`), by any of its ids."""
    loads = ("Skill", *old_names("Skill"))
    for (output,) in database.execute(
        "SELECT output FROM task_steps WHERE task_id=? AND name IN"
        f" ({','.join('?' * len(loads))}) AND status='completed'",
        (task_id, *loads),
    ):
        try:
            loaded: object = json.loads(output or "")
        except ValueError:
            continue
        if isinstance(loaded, dict):
            fields = cast(dict[str, object], loaded)
            if fields.get("name") == name and "error" not in fields:
                return True
    return False


def steps(
    database: sqlite3.Connection, task_id: str, *, whole: bool = False
) -> list[dict[str, str]]:
    """`task_id`'s steps, oldest first, each with its result's words cut to 200 characters; with
    `whole`, uncut (up to 4,000), for a reader that filters them before cutting them itself."""
    rows = database.execute(
        "SELECT call_id,name,arguments,status,output FROM task_steps WHERE task_id=? "
        "ORDER BY rowid",
        (task_id,),
    )
    found: list[dict[str, str]] = []
    for call_id, name, arguments, status, output in rows:
        result: dict[str, Any] = json.loads(output) if output else {}
        said = str(result.get("message", result.get("error", result.get("output", ""))))
        summary = said[:4000] if whole else said[:200]
        found.append(
            {
                "call_id": call_id,
                "name": name,
                "arguments": arguments,
                "status": status,
                "summary": summary,
            }
        )
    return found
