"""What a session resends byte for byte, and what it was built for: its frozen system prompt
and its pinned tools and catalog, kept once each in `frozen_texts` under the SHA-256 of their text
(sessions sharing one share the row), and the model, version of the main instructions and
trigger instructions the prompt was built with."""

import hashlib
import json
import sqlite3
from collections.abc import Sequence
from typing import Any, Literal

from atlas.store.db import transaction

type JsonObject = dict[str, Any]


def set_session_model(connection: sqlite3.Connection, session_id: str, model: str) -> None:
    """Record the model the session's frozen prompt is built for (its `Model:` line)."""
    with transaction(connection):
        connection.execute("UPDATE sessions SET model = ? WHERE id = ?", (model, session_id))


def set_prompt_version(connection: sqlite3.Connection, session_id: str, version: str) -> None:
    """Record the version of the main instructions the session's frozen prompt is built from."""
    with transaction(connection):
        connection.execute(
            "UPDATE sessions SET prompt_version = ? WHERE id = ?", (version, session_id)
        )


def set_session_instructions(
    connection: sqlite3.Connection, session_id: str, instructions: str | None
) -> None:
    """Record the trigger instructions the session's prompt is built with from now on."""
    with transaction(connection):
        connection.execute(
            "UPDATE sessions SET instructions = ? WHERE id = ?", (instructions, session_id)
        )


def freeze_system_prompt(connection: sqlite3.Connection, session_id: str, prompt: str) -> None:
    """Save the prompt every later run of the session resends byte for byte.

    Compression saves a rebuilt one in its place; the text replaced goes unless another session
    shares it.
    """
    digest = _freeze(connection, prompt)
    with transaction(connection):
        replaced = connection.execute(
            "SELECT system_prompt_hash FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        connection.execute(
            "UPDATE sessions SET system_prompt_hash = ? WHERE id = ?", (digest, session_id)
        )
        if replaced is not None and replaced[0] not in (None, digest):
            drop_unused(connection, replaced[0])


def frozen_system_prompt(connection: sqlite3.Connection, session_id: str) -> str | None:
    return _frozen(connection, session_id, "system_prompt_hash")


def freeze_tools(
    connection: sqlite3.Connection, session_id: str, tools: Sequence[JsonObject]
) -> None:
    """Pin the tools a session's runs offer the model, resent byte for byte like its prompt."""
    digest = _freeze(connection, json.dumps(list(tools), ensure_ascii=False))
    with transaction(connection):
        connection.execute("UPDATE sessions SET tools_hash = ? WHERE id = ?", (digest, session_id))


def frozen_tools(connection: sqlite3.Connection, session_id: str) -> list[JsonObject]:
    """The session's pinned tools; none for a session no run has started."""
    tools = _frozen(connection, session_id, "tools_hash")
    return [] if tools is None else json.loads(tools)


def freeze_tool_catalog(
    connection: sqlite3.Connection, session_id: str, catalog: Sequence[JsonObject]
) -> None:
    """Pin concrete schemas separately from model-facing definitions; version 1 is immutable."""
    digest = _freeze(
        connection, json.dumps({"version": 1, "tools": list(catalog)}, ensure_ascii=False)
    )
    with transaction(connection):
        replaced = connection.execute(
            "SELECT tool_catalog_hash FROM sessions WHERE id=?", (session_id,)
        ).fetchone()
        connection.execute(
            "UPDATE sessions SET tool_catalog_hash=? WHERE id=?", (digest, session_id)
        )
        if replaced is not None and replaced[0] not in (None, digest):
            drop_unused(connection, replaced[0])


def frozen_tool_catalog(connection: sqlite3.Connection, session_id: str) -> list[JsonObject]:
    """An empty catalog identifies a legacy direct-definition session."""
    raw = _frozen(connection, session_id, "tool_catalog_hash")
    if raw is None:
        return []
    pinned = json.loads(raw)
    if pinned.get("version") != 1:
        raise ValueError("Unsupported pinned tool catalog version; cannot safely resume.")
    return pinned["tools"]


def _freeze(connection: sqlite3.Connection, text: str) -> str:
    digest = hashlib.sha256(text.encode()).hexdigest()
    with transaction(connection):
        connection.execute(
            "INSERT OR IGNORE INTO frozen_texts (hash, text) VALUES (?, ?)", (digest, text)
        )
    return digest


def _frozen(
    connection: sqlite3.Connection,
    session_id: str,
    column: Literal["system_prompt_hash", "tools_hash", "tool_catalog_hash"],
) -> str | None:
    row = connection.execute(
        f"SELECT frozen_texts.text FROM sessions JOIN frozen_texts"
        f" ON frozen_texts.hash = sessions.{column} WHERE sessions.id = ?",
        (session_id,),
    ).fetchone()
    return row[0] if row else None


def drop_unused(connection: sqlite3.Connection, *hashes: str | None) -> None:
    """Delete these frozen texts unless a session still resends one."""
    placeholders = ", ".join("?" for _ in hashes)
    connection.execute(
        f"DELETE FROM frozen_texts WHERE hash IN ({placeholders})"
        " AND NOT EXISTS (SELECT 1 FROM sessions"
        " WHERE system_prompt_hash = frozen_texts.hash OR tools_hash = frozen_texts.hash"
        " OR tool_catalog_hash = frozen_texts.hash)",
        hashes,
    )
