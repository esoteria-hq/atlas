"""MCP App cards (GLOSSARY: MCP App card): the app a custom or hosted MCP tool answered with, as
its server served it, kept for the step that called the tool, so the chat shows the app under that
reply with the tool's arguments and answer. The app's page is kept once (`McpAppPage`), however
many steps show it
(docs/adr/2026-11-02-mcp-app-cards-run-sealed-and-call-back-through-the-engine.md)."""

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any, cast

from atlas.store.db import transaction


@dataclass(frozen=True)
class McpAppPage:
    id: str
    html: str
    # The https origins the app declared it reaches, and loads scripts, styles and pictures from.
    connect_domains: tuple[str, ...]
    resource_domains: tuple[str, ...]


@dataclass(frozen=True)
class McpAppCard:
    id: str
    session_id: str
    tool_call_id: str
    connection_id: str
    # How the connection is named ("Company CRM"), and the tool that answered.
    server: str
    tool: str
    page_id: str
    tool_input: dict[str, Any]
    # The tool's CallToolResult, as the server sent it.
    tool_result: dict[str, Any]
    created_at: float


_CARD = (
    "id,session_id,tool_call_id,connection_id,server,tool,page_id,tool_input,tool_result,created_at"
)
_PAGE = "id,html,connect_domains,resource_domains"


def add(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    connection_id: str,
    server: str,
    tool: str,
    uri: str,
    html: str,
    connect_domains: list[str],
    resource_domains: list[str],
    tool_input: dict[str, Any],
    tool_result: dict[str, Any],
    now: float,
) -> McpAppCard:
    """The card for the step `tool_call_id`, a step's first card kept; its page is the one already
    kept for this connection, address and content, else a new one."""
    connect, resource = json.dumps(connect_domains), json.dumps(resource_domains)
    digest = hashlib.sha256("\0".join((html, connect, resource)).encode()).hexdigest()
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO mcp_app_pages"
            "(id,connection_id,uri,digest,html,connect_domains,resource_domains)"
            " VALUES(?,?,?,?,?,?,?)",
            (uuid.uuid4().hex, connection_id, uri, digest, html, connect, resource),
        )
        (page_id,) = database.execute(
            "SELECT id FROM mcp_app_pages WHERE connection_id=? AND uri=? AND digest=?",
            (connection_id, uri, digest),
        ).fetchone()
        database.execute(
            f"INSERT OR IGNORE INTO mcp_app_cards({_CARD}) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                uuid.uuid4().hex,
                session_id,
                tool_call_id,
                connection_id,
                server,
                tool,
                page_id,
                json.dumps(tool_input),
                json.dumps(tool_result),
                now,
            ),
        )
    found = of_call(database, session_id, tool_call_id)
    assert found is not None
    return found


def find(database: sqlite3.Connection, card_id: str) -> McpAppCard | None:
    row = database.execute(f"SELECT {_CARD} FROM mcp_app_cards WHERE id=?", (card_id,)).fetchone()
    return _card(row) if row else None


def of_call(database: sqlite3.Connection, session_id: str, call_id: str) -> McpAppCard | None:
    row = database.execute(
        f"SELECT {_CARD} FROM mcp_app_cards WHERE session_id=? AND tool_call_id=?",
        (session_id, call_id),
    ).fetchone()
    return _card(row) if row else None


def of_session(database: sqlite3.Connection, session_id: str) -> list[McpAppCard]:
    """The session's app cards, oldest first."""
    return [
        _card(row)
        for row in database.execute(
            f"SELECT {_CARD} FROM mcp_app_cards WHERE session_id=? ORDER BY created_at,rowid",
            (session_id,),
        )
    ]


def pages(database: sqlite3.Connection, page_ids: list[str]) -> list[McpAppPage]:
    """The pages `page_ids` name, each once, in the order first named."""
    wanted = list(dict.fromkeys(page_ids))
    if not wanted:
        return []
    marks = ",".join("?" * len(wanted))
    found = {
        str(row[0]): _page(row)
        for row in database.execute(
            f"SELECT {_PAGE} FROM mcp_app_pages WHERE id IN ({marks})", wanted
        )
    }
    return [found[each] for each in wanted if each in found]


def _page(row: tuple[object, ...]) -> McpAppPage:
    identifier, html, connect_domains, resource_domains = row
    return McpAppPage(
        str(identifier),
        str(html),
        tuple(cast(list[str], json.loads(str(connect_domains)))),
        tuple(cast(list[str], json.loads(str(resource_domains)))),
    )


def _card(row: tuple[object, ...]) -> McpAppCard:
    (
        identifier,
        session,
        call,
        connection,
        server,
        tool,
        page,
        tool_input,
        tool_result,
        created_at,
    ) = row
    return McpAppCard(
        str(identifier),
        str(session),
        str(call),
        str(connection),
        str(server),
        str(tool),
        str(page),
        cast(dict[str, Any], json.loads(str(tool_input))),
        cast(dict[str, Any], json.loads(str(tool_result))),
        float(cast(float, created_at)),
    )
