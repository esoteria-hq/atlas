"""`SearchAtlasDocs`: read-only check of Atlas's capabilities, connectors (with live connection
status), desktop app map rows, and packaged guides before telling the user Atlas cannot do
something."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from atlas import paths
from atlas.apps import APPS
from atlas.native_connectors import NATIVE_CONNECTORS
from atlas.store.connections import list_connections
from atlas.tools.arguments import text
from atlas.tools.registry import JsonObject, ToolContext, register, schema_from_model
from atlas.tools.ui_map import visible_rows, visible_surfaces

type CapabilityKind = Literal["local_capability", "atlas_feature", "connector"]
type ConnectorLiveStatus = Literal["connected", "needs_reconnect", "not_connected"]

_MAX_CAPABILITIES = 8
_MAX_SURFACES = 6
_MAX_DOCS = 5
_MAX_EXCERPT_CHARS = 240
_MAX_DOC_BYTES = 65_536
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$")


@dataclass(frozen=True)
class BuiltinCapability:
    """A local Mac capability or first-party Atlas feature searchable alongside connectors."""

    id: str
    name: str
    kind: Literal["local_capability", "atlas_feature"]
    category: str
    description: str
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class DocSection:
    """One heading section indexed from `docs/guides/`."""

    path: str
    heading: str
    body: str


_BUILTIN_CAPABILITIES: tuple[BuiltinCapability, ...] = (
    BuiltinCapability(
        id="imessage",
        name="iMessage",
        kind="local_capability",
        category="messaging",
        description=(
            "Search, read, list conversations, open attachments, and send iMessages on Mac."
        ),
        aliases=("messages", "text", "texts", "sms"),
    ),
    BuiltinCapability(
        id="apple_notes",
        name="Apple Notes",
        kind="local_capability",
        category="notes",
        description="Search, read, create, and append notes in Apple Notes on Mac.",
        aliases=("notes", "mac notes"),
    ),
    BuiltinCapability(
        id="apple_mail",
        name="Apple Mail",
        kind="local_capability",
        category="mail",
        description="Search, read, and draft emails in Apple Mail on Mac.",
        aliases=("mac mail", "mail"),
    ),
    BuiltinCapability(
        id="obsidian",
        name="Obsidian",
        kind="local_capability",
        category="notes",
        description="Search, read, create, append, and edit notes in the user's Obsidian vault.",
        aliases=("obsidian vault", "markdown notes"),
    ),
    BuiltinCapability(
        id="contacts",
        name="Contacts",
        kind="local_capability",
        category="people",
        description="Find contacts in Mac Contacts, connected address books, and Atlas's People.",
        aliases=("mac contacts", "address book", "people", "rolodex"),
    ),
    BuiltinCapability(
        id="files",
        name="Files",
        kind="local_capability",
        category="files",
        description=(
            "Search, list, read, open, and edit files on the user's computer, connected drives, "
            "and the cloud computer."
        ),
        aliases=("computer files", "local files", "folders", "documents", "drive"),
    ),
    BuiltinCapability(
        id="calendar",
        name="Calendar",
        kind="atlas_feature",
        category="calendar",
        description=(
            "List calendar events, find free time, edit events, and read meeting transcripts."
        ),
        aliases=("events", "schedule", "free time", "meetings"),
    ),
    BuiltinCapability(
        id="vault",
        name="Vault",
        kind="atlas_feature",
        category="credentials",
        description=(
            "Store and fill saved logins and credentials in Atlas's Vault or a password manager."
        ),
        aliases=("passwords", "logins", "secrets", "password manager"),
    ),
    BuiltinCapability(
        id="browser",
        name="Browser",
        kind="atlas_feature",
        category="web",
        description=(
            "Open web pages, inspect elements, take screenshots, and automate websites in Atlas's "
            "browser."
        ),
        aliases=("web", "atlas browser", "cloud browser", "computer use"),
    ),
    BuiltinCapability(
        id="routines",
        name="Routines",
        kind="atlas_feature",
        category="automation",
        description=(
            "Create, update, and schedule recurring routines, standing checks, and built-in briefs."
        ),
        aliases=("schedules", "briefs", "morning brief", "recurring", "cron"),
    ),
    BuiltinCapability(
        id="canvas",
        name="Canvas",
        kind="atlas_feature",
        category="workspace",
        description="Create, read, edit, and list interactive Canvases and dashboards.",
        aliases=("canvases", "dashboard", "dashboards"),
    ),
    BuiltinCapability(
        id="make",
        name="Make",
        kind="atlas_feature",
        category="workspace",
        description=(
            "Create and publish documents, slide decks, spreadsheets, Canvases, and visual files."
        ),
        aliases=("documents", "decks", "slides", "spreadsheets", "artifacts", "publish"),
    ),
)


class SearchAtlasDocsParams(BaseModel):
    query: str = Field(
        min_length=1,
        max_length=240,
        description=(
            "Capability, integration, connector, or Atlas feature to verify before telling the "
            "user Atlas cannot do it."
        ),
    )
    include_connections: bool = Field(
        default=True,
        description=(
            "Include live connected / disconnected / reconnect-required status for matching "
            "connectors."
        ),
    )


def _tokens(value: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(_TOKEN_RE.findall(value.casefold())))


def _normalized(value: str) -> str:
    return " ".join(_TOKEN_RE.findall(value.casefold()))


def _token_score(
    token: str,
    *,
    primary_words: set[str],
    primary_joined: str,
    secondary_words: set[str],
    secondary_joined: str,
) -> tuple[int, bool]:
    if token in primary_words:
        return 24, True
    if token in primary_joined:
        return 14, True
    if token in secondary_words:
        return 10, False
    if len(token) >= 3 and token in secondary_joined:
        return 6, False
    return 0, False


def _score_text(
    query_norm: str,
    tokens: tuple[str, ...],
    *,
    primary: tuple[str, ...],
    secondary: tuple[str, ...],
) -> int:
    if not tokens:
        return 0
    primary_norms = [_normalized(part) for part in primary if part]
    secondary_norms = [_normalized(part) for part in secondary if part]
    primary_joined = " ".join(primary_norms)
    secondary_joined = " ".join(secondary_norms)
    primary_words = set(primary_joined.split())
    secondary_words = set(secondary_joined.split())

    scored = [
        _token_score(
            token,
            primary_words=primary_words,
            primary_joined=primary_joined,
            secondary_words=secondary_words,
            secondary_joined=secondary_joined,
        )
        for token in tokens
    ]
    matched = sum(1 for points, _ in scored if points > 0)
    primary_hit = any(is_primary for _, is_primary in scored)
    if not matched or (not primary_hit and matched * 2 < len(tokens)):
        return 0

    score = sum(points for points, _ in scored)
    if query_norm in primary_norms:
        score += 100
    elif query_norm and query_norm in primary_joined:
        score += 55
    elif query_norm and query_norm in secondary_joined:
        score += 25
    if len(tokens) > 1 and matched == len(tokens):
        score += 20
    return score


def _connection_statuses(database: sqlite3.Connection | None) -> dict[str, ConnectorLiveStatus]:
    if database is None:
        return {}
    by_provider: dict[str, set[str]] = {}
    for connection in list_connections(database):
        by_provider.setdefault(connection.provider, set()).add(connection.state)
    statuses: dict[str, ConnectorLiveStatus] = {}
    for provider, states in by_provider.items():
        if "connected" in states:
            statuses[provider] = "connected"
        elif "needs_reconnect" in states:
            statuses[provider] = "needs_reconnect"
        else:
            statuses[provider] = "not_connected"
    return statuses


def _native_connector_description(connector_id: str, tile_line: str, reads: str, draft: str) -> str:
    parts = [part.strip() for part in (tile_line, reads, draft) if part.strip()]
    if parts:
        return " ".join(parts)
    if connector_id == "custom_mcp":
        return "Connect any hosted MCP server by URL."
    return "Native Atlas connector."


def _builtin_matches(
    query_norm: str, tokens: tuple[str, ...]
) -> list[tuple[int, str, dict[str, Any]]]:
    ranked: list[tuple[int, str, dict[str, Any]]] = []
    for cap in _BUILTIN_CAPABILITIES:
        score = _score_text(
            query_norm,
            tokens,
            primary=(cap.id, cap.name, *cap.aliases),
            secondary=(cap.category, cap.description),
        )
        if score <= 0:
            continue
        ranked.append(
            (
                score,
                cap.name.casefold(),
                {
                    "id": cap.id,
                    "name": cap.name,
                    "kind": cap.kind,
                    "category": cap.category,
                    "description": cap.description,
                },
            )
        )
    return ranked


def _native_connector_matches(
    query_norm: str,
    tokens: tuple[str, ...],
    *,
    statuses: dict[str, ConnectorLiveStatus],
    include_connections: bool,
) -> tuple[list[tuple[int, str, dict[str, Any]]], set[str]]:
    ranked: list[tuple[int, str, dict[str, Any]]] = []
    seen: set[str] = set()
    for connector in NATIVE_CONNECTORS:
        seen.add(connector.id)
        tile = connector.tile
        tile_name = tile.name if tile and tile.name else connector.name
        category = tile.shelf if tile else "mcp"
        description = _native_connector_description(
            connector.id,
            tile.line if tile else "",
            f"Reads {tile.reads}." if tile else "",
            f"May draft: {tile.may_draft}." if tile and tile.may_draft else "",
        )
        score = _score_text(
            query_norm,
            tokens,
            primary=(connector.id, connector.name, tile_name),
            secondary=(category, description),
        )
        if score <= 0:
            continue
        entry: dict[str, Any] = {
            "id": connector.id,
            "name": tile_name,
            "kind": "connector",
            "category": category,
            "description": description,
        }
        if include_connections:
            entry["status"] = statuses.get(connector.id, "not_connected")
        ranked.append((score, tile_name.casefold(), entry))
    return ranked, seen


def _app_matches(
    query_norm: str,
    tokens: tuple[str, ...],
    *,
    seen_connectors: set[str],
    statuses: dict[str, ConnectorLiveStatus],
    include_connections: bool,
) -> list[tuple[int, str, dict[str, Any]]]:
    ranked: list[tuple[int, str, dict[str, Any]]] = []
    for app in APPS:
        if app.id in seen_connectors or app.switched_off is not None:
            continue
        desc_parts = [app.what, f"Reads {app.reads}."]
        if app.may_change:
            desc_parts.append(f"May change: {app.may_change}.")
        description = " ".join(desc_parts)
        score = _score_text(
            query_norm,
            tokens,
            primary=(app.id, app.name),
            secondary=(app.shelf, description),
        )
        if score <= 0:
            continue
        entry: dict[str, Any] = {
            "id": app.id,
            "name": app.name,
            "kind": "connector",
            "category": app.shelf,
            "description": description,
        }
        if include_connections:
            entry["status"] = statuses.get(app.id, "not_connected")
        ranked.append((score, app.name.casefold(), entry))
    return ranked


def _search_capabilities(
    query_norm: str,
    tokens: tuple[str, ...],
    *,
    statuses: dict[str, ConnectorLiveStatus],
    include_connections: bool,
) -> list[dict[str, Any]]:
    native_ranked, seen_connectors = _native_connector_matches(
        query_norm,
        tokens,
        statuses=statuses,
        include_connections=include_connections,
    )
    ranked = [
        *_builtin_matches(query_norm, tokens),
        *native_ranked,
        *_app_matches(
            query_norm,
            tokens,
            seen_connectors=seen_connectors,
            statuses=statuses,
            include_connections=include_connections,
        ),
    ]
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [entry for _, _, entry in ranked[:_MAX_CAPABILITIES]]


def _search_surfaces(query_norm: str, tokens: tuple[str, ...]) -> list[dict[str, Any]]:
    ranked: list[tuple[int, str, dict[str, Any]]] = []
    for surface_id, surface in visible_surfaces().items():
        title = str(surface.get("title", ""))
        for row in visible_rows(surface):
            label = str(row.get("label", ""))
            path = str(row.get("path", ""))
            about = str(row.get("about", ""))
            anchor = str(row.get("anchor", ""))
            score = _score_text(
                query_norm,
                tokens,
                primary=(surface_id, title, label, anchor),
                secondary=(path, about),
            )
            if score <= 0:
                continue
            ranked.append(
                (
                    score,
                    f"{surface_id}/{label.casefold()}",
                    {
                        "surface": surface_id,
                        "label": label,
                        "path": path,
                        "about": about,
                        "link": row.get("link"),
                    },
                )
            )
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [entry for _, _, entry in ranked[:_MAX_SURFACES]]


def _docs_guides_dir() -> Path:
    return paths.checkout() / "docs" / "guides"


def _read_bounded_utf8(path: Path) -> str:
    try:
        with path.open("rb") as handle:
            raw = handle.read(_MAX_DOC_BYTES)
    except OSError:
        return ""
    return raw.decode("utf-8", errors="replace")


def _sections_from_markdown(rel_path: str, content: str) -> list[DocSection]:
    sections: list[DocSection] = []
    heading = Path(rel_path).stem.replace("-", " ").title()
    lines: list[str] = []

    def flush() -> None:
        body = " ".join(" ".join(lines).split())
        if body:
            sections.append(DocSection(path=rel_path, heading=heading, body=body))

    for raw_line in content.splitlines():
        match = _HEADING_RE.match(raw_line)
        if match:
            flush()
            heading = match.group(2).strip()
            lines = []
        else:
            lines.append(raw_line.strip())
    flush()
    return sections


@cache
def _indexed_guide_sections(guides_root: Path) -> tuple[DocSection, ...]:
    if not guides_root.is_dir():
        return ()
    sections: list[DocSection] = []
    try:
        files = sorted(guides_root.rglob("*.md"))
    except OSError:
        return ()
    for file in files:
        content = _read_bounded_utf8(file)
        if not content:
            continue
        rel = file.relative_to(guides_root.parent.parent).as_posix()
        sections.extend(_sections_from_markdown(rel, content))
    return tuple(sections)


def _trim_excerpt(body: str) -> str:
    if len(body) <= _MAX_EXCERPT_CHARS:
        return body
    cut = body[: _MAX_EXCERPT_CHARS - 1].rstrip()
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return f"{cut}…"


def _search_docs(query_norm: str, tokens: tuple[str, ...]) -> list[dict[str, Any]]:
    sections = _indexed_guide_sections(_docs_guides_dir())
    if not sections:
        return []
    ranked: list[tuple[int, str, dict[str, Any]]] = []
    for section in sections:
        score = _score_text(
            query_norm,
            tokens,
            primary=(section.heading, section.path),
            secondary=(section.body,),
        )
        if score <= 0:
            continue
        ranked.append(
            (
                score,
                f"{section.path}#{section.heading.casefold()}",
                {
                    "path": section.path,
                    "heading": section.heading,
                    "excerpt": _trim_excerpt(section.body),
                },
            )
        )
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [entry for _, _, entry in ranked[:_MAX_DOCS]]


def _guidance(
    capabilities: list[dict[str, Any]],
    surfaces: list[dict[str, Any]],
    docs: list[dict[str, Any]],
) -> str:
    builtins: list[str] = [str(c["name"]) for c in capabilities if c["kind"] != "connector"]
    connected: list[str] = [str(c["name"]) for c in capabilities if c.get("status") == "connected"]
    reconnect: list[str] = [
        str(c["name"]) for c in capabilities if c.get("status") == "needs_reconnect"
    ]
    not_connected: list[str] = [
        str(c["name"]) for c in capabilities if c.get("status") == "not_connected"
    ]
    unchecked: list[str] = [
        str(c["name"]) for c in capabilities if c["kind"] == "connector" and "status" not in c
    ]

    if builtins or connected:
        ready = ", ".join(list(dict.fromkeys((*builtins, *connected)))[:3])
        return (
            f"Atlas supports this now ({ready} available/connected). Check live tools with "
            "GetDynamicTools before telling the user Atlas cannot do it."
        )
    if reconnect:
        names = ", ".join(reconnect[:3])
        return (
            f"Atlas supports {names}, and the connection needs reconnecting. Ask the user to "
            "reconnect it with AskToConnect instead of claiming Atlas lacks it."
        )
    if not_connected:
        names = ", ".join(not_connected[:3])
        return (
            f"Atlas supports {names}, which is not connected yet. Offer or use AskToConnect "
            "to connect it instead of telling the user Atlas cannot do it."
        )
    if unchecked:
        names = ", ".join(unchecked[:3])
        return (
            f"Atlas supports {names}. Re-run with include_connections=true or GetConnectorStatus "
            "to check whether it is connected before answering."
        )
    if surfaces or docs:
        return (
            "Atlas documents related app surfaces or guides above. Review them and check "
            "GetDynamicTools before telling the user Atlas cannot do this."
        )
    return (
        "No matching Atlas capability, connector, UI surface, or guide was found for this query. "
        "Check GetDynamicTools or AskToConnect if looking for a custom tool or app before refusing."
    )


def search_atlas_docs(args: JsonObject, context: ToolContext) -> str:
    query = text(args, "query")
    if query is None:
        return json.dumps(
            {
                "query": "",
                "matching_capabilities": [],
                "matching_surfaces": [],
                "matching_docs": [],
                "guidance": "Provide a non-empty capability, connector, or feature query.",
            },
            ensure_ascii=False,
        )
    raw_include = args.get("include_connections")
    include_connections = raw_include if isinstance(raw_include, bool) else True
    query_norm = _normalized(query)
    tokens = _tokens(query)
    statuses = _connection_statuses(context.database) if include_connections else {}
    capabilities = _search_capabilities(
        query_norm,
        tokens,
        statuses=statuses,
        include_connections=include_connections,
    )
    surfaces = _search_surfaces(query_norm, tokens)
    docs = _search_docs(query_norm, tokens)
    return json.dumps(
        {
            "query": query,
            "matching_capabilities": capabilities,
            "matching_surfaces": surfaces,
            "matching_docs": docs,
            "guidance": _guidance(capabilities, surfaces, docs),
        },
        ensure_ascii=False,
    )


register(
    "SearchAtlasDocs",
    schema_from_model(
        "Search Atlas's built-in capabilities, connectors (with live connected, needs_reconnect, "
        "or not_connected status), desktop app surfaces, and guides before telling the user Atlas "
        "cannot do something or lacks a feature. Returns matching_capabilities, matching_surfaces, "
        "matching_docs, and guidance. Not for reading a full desktop app surface (use ReadUiMap) "
        "or searching the public web (use WebSearch).",
        SearchAtlasDocsParams,
    ),
    search_atlas_docs,
    namespace="atlas",
    step=("check", "Atlas docs and capabilities"),
)
