"""Read-only Atlas Context MCP bridge (`POST /coding-mcp/<profile>/mcp`): lets running coding
harnesses query Atlas memory, Rolodex pages, documents, enabled skills, and the launching chat's
recent messages using the coding job's scoped bearer token (`store.coding_job_tokens`)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from atlas import config
from atlas.api import written_documents
from atlas.bearer import presented_token
from atlas.coding_mcp_route import PREFIX, SUFFIX
from atlas.credential_values import redact_values
from atlas.memory.store import PROMPT_ORDER, memory_snapshot
from atlas.skills import catalog as skill_catalog
from atlas.store import briefs, coding_job_tokens, coding_jobs, rolodex_pages, sessions, tasks
from atlas.store.coding_job_tokens import Holder
from atlas.text_security import redact

_PROTOCOL_VERSION = "2024-11-05"
_MAX_TEXT = 24_000
_MAX_CHAT_LIMIT = 50
_DEFAULT_CHAT_LIMIT = 20
_MAX_MESSAGE_CHARS = 2_000

_READ_ONLY_ANNOTATIONS: dict[str, bool] = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}

_TOOLS: list[dict[str, Any]] = [
    {
        "name": "atlas_memory_search",
        "description": (
            "Search Atlas's profile memory files (USER.md and MEMORY.md) for facts and preferences."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Keywords to match against memory entries (empty for overview).",
                }
            },
            "additionalProperties": False,
        },
        "annotations": _READ_ONLY_ANNOTATIONS,
    },
    {
        "name": "atlas_rolodex_find",
        "description": "Search Atlas Rolodex pages (people, companies, groups) by name or text.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search words to match against Rolodex pages.",
                }
            },
            "additionalProperties": False,
        },
        "annotations": _READ_ONLY_ANNOTATIONS,
    },
    {
        "name": "atlas_documents_list",
        "description": "List matching Atlas documents and briefs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": (
                        "Optional text filter matched against document title or preview."
                    ),
                }
            },
            "additionalProperties": False,
        },
        "annotations": _READ_ONLY_ANNOTATIONS,
    },
    {
        "name": "atlas_skills_read",
        "description": (
            "List enabled Atlas skills when `name` is omitted, or read one skill's `SKILL.md`."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Optional skill name or source-qualified skill id to read.",
                }
            },
            "additionalProperties": False,
        },
        "annotations": _READ_ONLY_ANNOTATIONS,
    },
    {
        "name": "atlas_chat_context",
        "description": (
            "Read recent user and assistant messages from the Atlas chat session that launched"
            " this coding job."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": _MAX_CHAT_LIMIT,
                    "description": "Maximum number of recent messages to return (default 20).",
                }
            },
            "additionalProperties": False,
        },
        "annotations": _READ_ONLY_ANNOTATIONS,
    },
]


def add_coding_mcp_routes(
    app: FastAPI,
    database: sqlite3.Connection,
    profile: str,
    clock: Callable[[], datetime],
) -> None:
    """Serve `POST /coding-mcp/<profile>/mcp` on `app`; `RequireProfileToken` lets it through
    without the profile token, and this route checks the coding job's own scoped token."""
    bridge = _CodingMcpBridge(database, profile, clock)

    @app.post(PREFIX + "{named}" + SUFFIX)
    async def coding_mcp(named: str, request: Request) -> Response:
        return await bridge.handle(named, request)


class _CodingMcpBridge:
    def __init__(
        self,
        database: sqlite3.Connection,
        profile: str,
        clock: Callable[[], datetime],
    ) -> None:
        self._database = database
        self._profile = profile
        self._clock = clock

    async def handle(self, named: str, request: Request) -> Response:
        if named != self._profile:
            return JSONResponse({"error": "There is no Atlas Context MCP here."}, status_code=404)
        token = presented_token(request.scope)
        now = self._clock().timestamp()
        held = coding_job_tokens.holder(self._database, token, now=now) if token else None
        if held is None:
            return JSONResponse(
                {"error": "This coding job's token isn't valid."},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            raw: object = json.loads(await request.body())
        except ValueError:
            return _rpc_error(None, -32700, "Parse error.", status=400)
        if not isinstance(raw, dict):
            return _rpc_error(None, -32600, "Invalid Request.", status=400)
        payload = cast(dict[str, Any], raw)
        req_id = payload.get("id")
        method = payload.get("method")
        if not isinstance(method, str) or not method:
            return _rpc_error(req_id, -32600, "Invalid Request: method is required.", status=400)
        raw_params = payload.get("params")
        params: dict[str, Any] = (
            cast(dict[str, Any], raw_params) if isinstance(raw_params, dict) else {}
        )
        return self._dispatch(held, req_id, method, params)

    def _dispatch(
        self,
        held: Holder,
        req_id: Any,
        method: str,
        params: dict[str, Any],
    ) -> Response:
        if method == "initialize":
            version = params.get("protocolVersion")
            return _rpc_result(
                req_id,
                {
                    "protocolVersion": version if isinstance(version, str) else _PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "atlas-context", "version": "1.0.0"},
                },
            )
        if method == "notifications/initialized":
            if req_id is None:
                return Response(status_code=202)
            return _rpc_result(req_id, {})
        if method == "tools/list":
            return _rpc_result(req_id, {"tools": _TOOLS})
        if method == "tools/call":
            return self._call_tool(held, req_id, params)
        return _rpc_error(req_id, -32601, f"Method not found: {method}")

    def _call_tool(self, held: Holder, req_id: Any, params: dict[str, Any]) -> Response:
        name = params.get("name")
        if not isinstance(name, str) or not name:
            return _rpc_error(req_id, -32602, "Tool name is required.")
        raw_args = params.get("arguments")
        if raw_args is None:
            arguments: dict[str, Any] = {}
        elif isinstance(raw_args, dict):
            arguments = cast(dict[str, Any], raw_args)
        else:
            return _rpc_error(req_id, -32602, "Tool arguments must be an object.")
        if name == "atlas_memory_search":
            text_out, err_out = self._memory_search(arguments)
            structured = False
        elif name == "atlas_rolodex_find":
            text_out, err_out = self._rolodex_find(arguments)
            structured = True
        elif name == "atlas_documents_list":
            text_out, err_out = self._documents_list(arguments)
            structured = True
        elif name == "atlas_skills_read":
            text_out, err_out, structured = self._skills_read(arguments)
        elif name == "atlas_chat_context":
            text_out, err_out = self._chat_context(held, arguments)
            structured = True
        else:
            return _rpc_error(req_id, -32602, f"Unknown tool: {name}")
        safe = text_out if structured else _safe_text(text_out)
        return _rpc_result(
            req_id,
            {"content": [{"type": "text", "text": safe}], "isError": err_out},
        )

    def _memory_search(self, arguments: dict[str, Any]) -> tuple[str, bool]:
        query = str(arguments.get("query") or "").strip()
        snapshot = memory_snapshot()
        if not snapshot.available:
            return "Memory is currently unavailable.", True
        terms = [term for term in query.lower().split() if term]
        all_matches: list[str] = []
        partial_matches: list[str] = []
        for target in PROMPT_ORDER:
            block = snapshot.blocks.get(target, "")
            if not block:
                continue
            label = "USER.md" if target == "user" else "MEMORY.md"
            for line in block.splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("═") or stripped.startswith("Background"):
                    continue
                if stripped.startswith(("USER.md (", "MEMORY.md (")):
                    continue
                lowered = stripped.lower()
                if not terms or all(term in lowered for term in terms):
                    all_matches.append(f"[{label}] {stripped}")
                elif any(term in lowered for term in terms):
                    partial_matches.append(f"[{label}] {stripped}")
        chosen = (all_matches or partial_matches)[:60]
        if not chosen:
            return "No matching memory entries found.", False
        return "\n".join(chosen), False

    def _rolodex_find(self, arguments: dict[str, Any]) -> tuple[str, bool]:
        query = str(arguments.get("query") or "").strip()
        if query:
            found = rolodex_pages.search(query, limit=15)
            results = [
                {
                    "name": _safe_text(hit.page.name, limit=200),
                    "kind": hit.page.kind,
                    "path": hit.page.path,
                    "updated": hit.page.updated,
                    **({"snippet": _safe_text(hit.said, limit=400)} if hit.said else {}),
                }
                for hit in found.hits
            ]
        else:
            results = [
                {
                    "name": _safe_text(page.name, limit=200),
                    "kind": page.kind,
                    "path": page.path,
                    "updated": page.updated,
                }
                for page in rolodex_pages.listed()[:15]
            ]
        return _bounded_json("results", results), False

    def _documents_list(self, arguments: dict[str, Any]) -> tuple[str, bool]:
        query = str(arguments.get("query") or "").strip().lower()
        zone = config.rep_timezone()
        today = self._clock().astimezone(zone).date()
        seen: set[str] = set()
        items: list[dict[str, Any]] = []
        for doc in written_documents.listed(self._database, today, zone):
            seen.add(doc.id)
            items.append(
                {
                    "id": doc.id,
                    "kind": doc.kind,
                    "title": _safe_text(doc.title, limit=200),
                    "for_date": doc.for_date,
                    "preview": _safe_text(doc.preview, limit=400),
                    **({"file_name": doc.file_name} if doc.file_name else {}),
                }
            )
        for raw_brief in briefs.documents(self._database):
            brief_id = str(raw_brief["id"])
            if brief_id in seen:
                continue
            seen.add(brief_id)
            summary = briefs.summary(raw_brief)
            items.append(
                {
                    "id": brief_id,
                    "kind": str(summary.get("kind") or "brief"),
                    "title": _safe_text(str(summary.get("title") or ""), limit=200),
                    "for_date": str(summary.get("for_date") or ""),
                    "preview": _safe_text(str(summary.get("preview") or ""), limit=400),
                }
            )
        if query:
            terms = [term for term in query.split() if term]
            items = [
                item
                for item in items
                if all(
                    term in f"{item['title']} {item['preview']} {item.get('file_name', '')}".lower()
                    for term in terms
                )
            ]
        return _bounded_json("documents", items[:30]), False

    def _skills_read(self, arguments: dict[str, Any]) -> tuple[str, bool, bool]:
        raw_name = arguments.get("name")
        name = str(raw_name).strip() if isinstance(raw_name, str) else ""
        if not name:
            enabled = [
                {
                    "id": skill.id,
                    "name": skill.name,
                    "description": _safe_text(skill.description, limit=200),
                    "origin": skill.origin,
                }
                for skill in skill_catalog.effective(skill_catalog.catalog())
                if skill.enabled and not skill.problem
            ]
            return _bounded_json("skills", enabled), False, True
        try:
            loaded = skill_catalog.load(name, file_path="SKILL.md", inspection=False)
        except ValueError as error:
            return str(error), True, False
        return str(loaded.get("content") or ""), False, False

    def _chat_context(self, held: Holder, arguments: dict[str, Any]) -> tuple[str, bool]:
        raw_limit = arguments.get("limit", _DEFAULT_CHAT_LIMIT)
        if isinstance(raw_limit, bool) or not isinstance(raw_limit, int):
            limit = _DEFAULT_CHAT_LIMIT
        else:
            limit = max(1, min(_MAX_CHAT_LIMIT, raw_limit))
        task = tasks.find(self._database, held.task_id)
        if task is None:
            job = coding_jobs.find(self._database, held.job_id)
            task = tasks.find(self._database, job.task_id) if job else None
        if task is None:
            return json.dumps({"session_id": None, "messages": []}, ensure_ascii=False), False
        history = sessions.display_history(self._database, task.session_id)
        visible = [
            each
            for each in history
            if each.role in ("user", "assistant")
            and not each.display_metadata.hidden
            and each.content.strip()
        ]
        recent = visible[-limit:]
        formatted = [
            {
                "role": each.role,
                "text": _safe_text(each.content.strip(), limit=_MAX_MESSAGE_CHARS),
                "created_at": each.created_at,
            }
            for each in recent
        ]
        return json.dumps({"session_id": task.session_id, "messages": formatted}), False


def _bounded_json(key: str, items: list[dict[str, Any]], *, limit: int = _MAX_TEXT) -> str:
    kept: list[dict[str, Any]] = []
    used = len(key) + 32
    truncated = False
    for item in items:
        encoded = json.dumps(item, ensure_ascii=False)
        if kept and used + len(encoded) + 2 > limit:
            truncated = True
            break
        kept.append(item)
        used += len(encoded) + 2
    payload: dict[str, Any] = {key: kept}
    if truncated:
        payload["truncated"] = True
    return json.dumps(payload, ensure_ascii=False)


def _safe_text(text: str, *, limit: int = _MAX_TEXT) -> str:
    cleaned = redact(redact_values(text))
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 3] + "..."


def _rpc_result(req_id: Any, result: dict[str, Any]) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": result})


def _rpc_error(req_id: Any, code: int, message: str, *, status: int = 200) -> JSONResponse:
    return JSONResponse(
        {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}},
        status_code=status,
    )
