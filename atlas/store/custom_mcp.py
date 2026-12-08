"""Profile-local hosted MCP configuration and selected contracts; credentials live elsewhere."""

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any, cast

from atlas.store import connections
from atlas.store.db import transaction

type Json = dict[str, Any]


@dataclass(frozen=True)
class SavedMcp:
    id: str
    name: str
    url: str
    auth: str
    registration: str
    generation: int
    revision: int
    tools: list[Json]
    checked_at: float
    state: str
    problem: str | None
    preset_id: str | None = None
    transport: str = "http"
    command: str = ""
    args: tuple[str, ...] = ()
    env_keys: tuple[str, ...] = ()

    @property
    def credential_id(self) -> str:
        """Immutable credential generation, so a crash cannot rebind an older review."""
        return f"mcp-{self.id}-g{self.generation}"


def digest(tool: Json) -> str:
    """The canonical name, description and input schema that a selection authorizes."""
    contract = {k: tool[k] for k in ("name", "description", "input_schema")}
    return hashlib.sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest()


def get(database: sqlite3.Connection, connection_id: str) -> SavedMcp:
    row = database.execute(
        "SELECT c.id,c.name,m.url,m.auth,m.registration,m.generation,m.revision,m.tools,"
        "m.checked_at,c.state,c.problem,m.preset_id,m.transport,m.command,m.args,m.env_keys "
        "FROM custom_mcp m JOIN connections c ON c.id=m.connection_id WHERE c.id=?",
        (connection_id,),
    ).fetchone()
    if row is None:
        raise ValueError("This custom MCP connection is no longer available.")
    return SavedMcp(
        row[0],
        row[1],
        row[2],
        row[3],
        row[4],
        row[5],
        row[6],
        cast(list[Json], json.loads(row[7])),
        row[8],
        row[9],
        row[10],
        row[11],
        row[12],
        row[13],
        tuple(cast(list[str], json.loads(row[14]))),
        tuple(cast(list[str], json.loads(row[15]))),
    )


def listing(database: sqlite3.Connection) -> list[SavedMcp]:
    return [
        get(database, row[0])
        for row in database.execute("SELECT connection_id FROM custom_mcp ORDER BY rowid")
    ]


def save(
    database: sqlite3.Connection,
    *,
    name: str,
    url: str,
    auth: str,
    tools: list[Json],
    now: float,
    connection_id: str | None = None,
    expected_generation: int = 0,
    registration: str = "",
    preset_id: str | None = None,
    transport: str = "http",
    command: str = "",
    args: tuple[str, ...] = (),
    env_keys: tuple[str, ...] = (),
) -> SavedMcp:
    """Create an independent slot or replace one unchanged credential generation atomically."""
    with transaction(database):
        old = get(database, connection_id) if connection_id else None
        if old and (
            old.transport != transport
            or old.url != url
            or old.command != command
            or old.args != args
            or old.generation != expected_generation
            or old.preset_id is not None
            and old.preset_id != preset_id
        ):
            raise ValueError("This connection changed during setup. Start again.")
        if old:
            database.execute(
                "UPDATE connections SET name=?,state='connected',problem=NULL,connected_at=? "
                "WHERE id=?",
                (name, now, old.id),
            )
            database.execute(
                "UPDATE custom_mcp SET auth=?,registration=?,tools=?,checked_at=?,preset_id=?,"
                "env_keys=?,generation=generation+1,revision=revision+1 WHERE connection_id=?",
                (
                    auth,
                    registration,
                    json.dumps(tools),
                    now,
                    preset_id,
                    json.dumps(list(env_keys)),
                    old.id,
                ),
            )
            return get(database, old.id)
        account = connections.save_connection(
            database,
            provider="custom_mcp",
            address="",
            name=name,
            scopes=(),
            now=now,
            key=uuid.uuid4().hex,
        )
        database.execute(
            "INSERT INTO custom_mcp"
            "(connection_id,url,auth,registration,tools,checked_at,preset_id,"
            "transport,command,args,env_keys) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                account.id,
                url,
                auth,
                registration,
                json.dumps(tools),
                now,
                preset_id,
                transport,
                command,
                json.dumps(list(args)),
                json.dumps(list(env_keys)),
            ),
        )
        return get(database, account.id)


def refresh(
    database: sqlite3.Connection, connection_id: str, tools: list[Json], now: float
) -> SavedMcp:
    """Keep only selections of unchanged contracts; new or changed tools stay disabled."""
    with transaction(database):
        old = get(database, connection_id)
        selected = {t["digest"] for t in old.tools if t["enabled"]}
        updated = [{**t, "enabled": t["digest"] in selected} for t in tools]
        database.execute(
            "UPDATE custom_mcp SET tools=?,checked_at=?,revision=revision+? WHERE connection_id=?",
            (json.dumps(updated), now, int(updated != old.tools), connection_id),
        )
        return get(database, connection_id)


def update(
    database: sqlite3.Connection,
    connection_id: str,
    *,
    name: str | None = None,
    selected: list[str] | None = None,
) -> SavedMcp:
    """Rename without changing authority, or explicitly select current tool contracts."""
    with transaction(database):
        old = get(database, connection_id)
        if name is not None:
            database.execute("UPDATE connections SET name=? WHERE id=?", (name, connection_id))
        if selected is not None:
            if set(selected) - {t["name"] for t in old.tools}:
                raise ValueError("Refresh tools before selecting a tool the server has not listed.")
            tools = [{**t, "enabled": t["name"] in selected} for t in old.tools]
            database.execute(
                "UPDATE custom_mcp SET tools=?,revision=revision+1 WHERE connection_id=?",
                (json.dumps(tools), connection_id),
            )
        return get(database, connection_id)
