"""The nonsecret world a whole-run Rerun records and restores in its throwaway profile."""

import sqlite3
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any, cast

from pydantic import TypeAdapter, ValidationError

from atlas import paths
from atlas.harness import task_authority
from atlas.store import frozen_prompts, tasks
from atlas.store.db import transaction
from atlas.store.sessions import active_history, find_session


def capture(database: sqlite3.Connection, task: tasks.Task) -> dict[str, Any]:
    """The run's behavior settings, accounts, directions, prompt pins and active history;
    credential files and media are never read."""
    session = find_session(database, task.session_id)
    authority = task_authority.of(database, task)
    visible = {message.id for message in active_history(database, task.session_id)}
    messages = _rows(
        database,
        "SELECT id, session_id, role, content, api_content, tool_calls, tool_call_id, tool_name,"
        " reasoning_items, active, compacted, display_metadata, created_at, summary, task_id,"
        " reasoning_model, source_refs FROM messages WHERE session_id = ?",
        (task.session_id,),
    )
    try:
        settings = paths.config_file().read_text()
    except OSError:
        settings = ""
    return {
        "version": 2,
        "authority": asdict(authority),
        "task": asdict(task),
        "config": settings,
        "connections": _rows(
            database,
            "SELECT id, provider, address, account_key, name, scopes, state, problem,"
            " connected_at, workspace_id, workspace_name, workspace_address, crm_account_id,"
            " crm_account_name, crm_account_address, crm_user, settings, notice, connected_by,"
            " atlas_supplied FROM connections",
        ),
        "session_instructions": session.instructions if session else None,
        "tools": frozen_prompts.frozen_tools(database, task.session_id),
        "catalog": frozen_prompts.frozen_tool_catalog(database, task.session_id),
        "messages": [message for message in messages if message["id"] in visible],
    }


def authority(state: dict[str, Any]) -> task_authority.Authority | None:
    """Read version 2 trust; legacy directions allow preparation, never typed yes."""
    saved = state.get("authority")
    if state.get("version") != 2 or not isinstance(saved, dict):
        return None
    saved = cast(dict[str, Any], saved)
    if set(saved) != {field.name for field in fields(task_authority.Authority)}:
        return None
    # Version 2 predates input provenance. Keep its work replayable without minting a typed yes.
    directions = saved.get("user_directions")
    if isinstance(directions, list):
        saved = {
            **saved,
            "user_directions": [
                {"input_kind": "spoken", **cast(dict[str, Any], direction)}
                if isinstance(direction, dict)
                else direction
                for direction in cast(list[Any], directions)
            ],
        }
    try:
        return TypeAdapter(task_authority.Authority).validate_python(saved)
    except ValidationError:
        return None


def restore(
    database: sqlite3.Connection, home: Path, session_id: str, state: dict[str, Any]
) -> None:
    """Restore only a Rerun's throwaway copy. Later messages stay stored but inactive; original
    history survives compression, and today's prompt rebuild uses the original instructions."""
    (home / "config.yaml").write_text(state.get("config", ""))
    with transaction(database):
        database.execute("DELETE FROM connections")
        for row in state["connections"]:
            columns = [column[1] for column in database.execute("PRAGMA table_info(connections)")]
            kept = [name for name in columns if name in row]
            fields, marks = ",".join(kept), ",".join("?" for _ in kept)
            database.execute(
                f"INSERT INTO connections ({fields}) VALUES ({marks})",
                [row[name] for name in kept],
            )
        database.execute(
            "UPDATE messages SET active = 0, compacted = 0 WHERE session_id = ?", (session_id,)
        )
        columns = [column[1] for column in database.execute("PRAGMA table_info(messages)")]
        for message in state["messages"]:
            kept = [name for name in columns if name in message]
            fields, marks = ",".join(kept), ",".join("?" for _ in kept)
            updates = ",".join(f"{name}=excluded.{name}" for name in kept if name != "id")
            database.execute(
                f"INSERT INTO messages ({fields}) VALUES ({marks}) ON CONFLICT(id)"
                f" DO UPDATE SET {updates}",
                [message[name] for name in kept],
            )
        frozen_prompts.freeze_tools(database, session_id, state["tools"])
        frozen_prompts.freeze_tool_catalog(database, session_id, state["catalog"])
        frozen_prompts.set_session_instructions(database, session_id, state["session_instructions"])
        frozen_prompts.set_prompt_version(database, session_id, "")


def history(database: sqlite3.Connection, task: tasks.Task, state: dict[str, Any]) -> None:
    """Bind only the recorded visible messages to the fresh replay task; task-scoped history
    must not hide its predecessor's tool results and resumed answers."""
    with transaction(database):
        database.executemany(
            "UPDATE messages SET task_id=? WHERE id=? AND session_id=?",
            [(task.id, row["id"], task.session_id) for row in state["messages"]],
        )


def directions(
    database: sqlite3.Connection, task_id: str, authority: task_authority.Authority
) -> None:
    """Give the Rerun's newly admitted task the directions its original run began with."""
    with transaction(database):
        database.execute("DELETE FROM task_authority WHERE task_id = ?", (task_id,))
        database.executemany(
            "INSERT INTO task_authority (task_id,instruction,created_at,input_kind)"
            " VALUES (?,?,?,?)",
            [
                (task_id, direction.text, direction.created_at, direction.input_kind)
                for direction in authority.user_directions
            ],
        )


def _rows(
    database: sqlite3.Connection, query: str, arguments: tuple[Any, ...] = ()
) -> list[dict[str, Any]]:
    cursor = database.execute(query, arguments)
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor]
