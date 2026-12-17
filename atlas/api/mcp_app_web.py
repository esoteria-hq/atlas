"""Web sandboxed MCP App serving (`GET /mcp-apps/{card_id}`) and read-only subagent card
bubbling (`bubble_helper_mcp_card`).

Serves each MCP App's HTML sealed behind a strict sandbox CSP (`sandbox allow-scripts`, no
`allow-same-origin`, no cookies, no network exfiltration outside declared HTTPS origins) and
authenticated via either a signed short-lived view token (`?token=...`) or the profile's bearer
token / same-origin auth cookie.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from typing import Any, cast

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response

from atlas.api import auth
from atlas.api import mcp_app_cards as mcp_app_cards_api
from atlas.api.contracts.mcp_apps import McpAppCardPayload
from atlas.bearer import presented_token
from atlas.harness.wall_clock import utc_now
from atlas.store import mcp_app_cards
from atlas.store.mcp_app_cards import McpAppCard as StoredCard
from atlas.store.mcp_app_cards import McpAppPage as StoredPage

VIEW_TOKEN_TTL_SECONDS = 300.0
MOST_ORIGINS = 20
_ORIGIN = re.compile(r"^https://(\*\.)?[a-z0-9-]+(\.[a-z0-9-]+)+(:[0-9]{1,5})?$")
_DEFAULT_SIGNING_SECRET = secrets.token_bytes(32)
_ALLOWED_HELPER_KINDS = frozenset({"executor", "knowledgeWork", "knowledge_work", "helper"})

type Clock = Callable[[], float | int | datetime]


def _now_seconds(clock: Clock | None) -> float:
    if clock is None:
        return utc_now().timestamp()
    current = clock()
    if isinstance(current, datetime):
        return current.timestamp()
    return float(current)


def _secret_bytes(secret: bytes | str | None) -> bytes:
    if secret is None:
        return _DEFAULT_SIGNING_SECRET
    return secret.encode("utf-8") if isinstance(secret, str) else secret


def _filtered_origins(origins: Sequence[str]) -> list[str]:
    kept: list[str] = []
    for raw in origins:
        origin = raw.strip().lower().rstrip("/")
        if _ORIGIN.match(origin) and origin not in kept:
            kept.append(origin)
    return kept[:MOST_ORIGINS]


def _mcp_app_web_csp(
    connect_domains: Sequence[str] = (),
    resource_domains: Sequence[str] = (),
) -> str:
    """Build the strict sandbox Content-Security-Policy for an MCP App served on Web.

    `sandbox allow-scripts` omits `allow-same-origin` so the frame gets a unique opaque origin
    with no access to Atlas cookies, storage, or parent DOM. Inline MCP App bundles run under
    `script-src 'unsafe-inline'` and `style-src 'unsafe-inline'`, while network access stays
    closed unless the app explicitly declared HTTPS origins.
    """
    resources = _filtered_origins(resource_domains)
    connects = _filtered_origins(connect_domains)
    script_src = " ".join(("'unsafe-inline'", *resources))
    style_src = " ".join(("'unsafe-inline'", *resources))
    img_src = " ".join(("data:", "https:", "blob:"))
    font_src = " ".join(("data:", *resources))
    media_src = " ".join(("data:", "blob:", *resources))
    directives = [
        "sandbox allow-scripts",
        "default-src 'none'",
        f"img-src {img_src}",
        f"style-src {style_src}",
        f"script-src {script_src}",
        f"font-src {font_src}",
        f"media-src {media_src}",
        *(["connect-src " + " ".join(connects)] if connects else []),
        "frame-src 'none'",
        "form-action 'none'",
        "base-uri 'none'",
        "frame-ancestors 'self'",
        "webrtc 'block'",
    ]
    return "; ".join(directives)


def issue_mcp_app_view_token(
    card_id: str,
    *,
    secret: bytes | str | None = None,
    ttl_seconds: float = VIEW_TOKEN_TTL_SECONDS,
    now: float | None = None,
) -> str:
    """Issue a signed short-lived view token bound to `card_id`."""
    issued_at = utc_now().timestamp() if now is None else float(now)
    expires_at = int(issued_at + max(1.0, float(ttl_seconds)))
    nonce = secrets.token_urlsafe(12)
    payload = f"{card_id}:{expires_at}:{nonce}".encode()
    signature = hmac.new(_secret_bytes(secret), payload, hashlib.sha256).hexdigest()
    return f"{expires_at}.{nonce}.{signature}"


def _verify_mcp_app_view_token(
    token: str,
    card_id: str,
    *,
    secret: bytes | str | None = None,
    now: float | None = None,
) -> bool:
    """Verify a signed view token for `card_id`, rejecting expired, malformed, or wrong-card
    tokens."""
    if not token or not card_id:
        return False
    parts = token.split(".")
    if len(parts) != 3:
        return False
    exp_raw, nonce, presented_sig = parts
    if not exp_raw.isdigit() or not nonce or not presented_sig:
        return False
    expires_at = int(exp_raw)
    current = utc_now().timestamp() if now is None else float(now)
    if expires_at < int(current):
        return False
    payload = f"{card_id}:{expires_at}:{nonce}".encode()
    expected_sig = hmac.new(_secret_bytes(secret), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(presented_sig, expected_sig)


def _is_authenticated(
    request: Request,
    card_id: str,
    token: str | None,
    *,
    secret: bytes | str | None,
    now: float,
) -> bool:
    if token is not None:
        return _verify_mcp_app_view_token(token, card_id, secret=secret, now=now)
    return auth.is_profile_token(presented_token(request.scope))


def _mcp_app_web_router(
    database: sqlite3.Connection,
    *,
    clock: Clock | None = None,
    signing_secret: bytes | str | None = None,
) -> APIRouter:
    """FastAPI router serving sealed MCP App HTML at `GET /mcp-apps/{card_id}`."""
    router = APIRouter()
    secret = _secret_bytes(signing_secret)

    @router.post("/mcp-apps/{card_id}/token", response_model=None)
    async def issue_view_token(card_id: str, request: Request) -> Response:
        if not auth.is_profile_token(presented_token(request.scope)):
            return PlainTextResponse("Authentication required.", status_code=401)
        card = mcp_app_cards.find(database, card_id)
        if card is None:
            return PlainTextResponse("This MCP App isn't kept any more.", status_code=404)
        now = _now_seconds(clock)
        signed = issue_mcp_app_view_token(card_id, secret=secret, now=now)
        return JSONResponse(
            {
                "card_id": card_id,
                "token": signed,
                "url": f"/mcp-apps/{card_id}?token={signed}",
                "expires_in": int(VIEW_TOKEN_TTL_SECONDS),
            },
            headers={"Cache-Control": "private, no-store"},
        )

    @router.get("/mcp-apps/{card_id}", response_class=HTMLResponse)
    async def serve_mcp_app(
        card_id: str,
        request: Request,
        token: str | None = None,
    ) -> Response:
        now = _now_seconds(clock)
        if not _is_authenticated(request, card_id, token, secret=secret, now=now):
            return PlainTextResponse("Invalid or expired MCP App view token.", status_code=401)
        card = mcp_app_cards.find(database, card_id)
        if card is None:
            return PlainTextResponse("This MCP App isn't kept any more.", status_code=404)
        pages = mcp_app_cards.pages(database, [card.page_id])
        if not pages:
            return PlainTextResponse("This MCP App's page isn't kept any more.", status_code=404)
        page = pages[0]
        return HTMLResponse(
            content=page.html,
            headers={
                "Content-Security-Policy": _mcp_app_web_csp(
                    page.connect_domains, page.resource_domains
                ),
                "Cross-Origin-Opener-Policy": "same-origin",
                "Cache-Control": "private, no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
            },
        )

    return router


def mount_mcp_app_web_routes(
    app: FastAPI,
    database_or_engine: Any,
    *,
    clock: Clock | None = None,
    signing_secret: bytes | str | None = None,
) -> None:
    """Mount Web sandboxed MCP App routes on `app`, accepting a SQLite connection or Engine."""
    resolved_clock = clock
    if isinstance(database_or_engine, sqlite3.Connection):
        database = database_or_engine
    else:
        using = getattr(database_or_engine, "using", database_or_engine)
        database = cast(sqlite3.Connection, using.database)
        if resolved_clock is None:
            resolved_clock = getattr(using, "clock", None)
    app.include_router(
        _mcp_app_web_router(database, clock=resolved_clock, signing_secret=signing_secret)
    )


def _field(source: Any, key: str, default: Any = None) -> Any:
    if isinstance(source, Mapping):
        return cast(Mapping[str, Any], source).get(key, default)
    return getattr(source, key, default)


def _has_write_indicator(source: Any) -> bool:
    if any(_field(source, flag, None) is False for flag in ("read_only", "readOnly")):
        return True
    if any(
        _field(source, flag, None) is True
        for flag in ("writable", "write_capable", "can_write", "mutates")
    ):
        return True
    return any(
        isinstance(value, str) and value.strip().lower() != "read"
        for value in (_field(source, "effect", None), _field(source, "effect_kind", None))
    )


def _is_read_only_card(card: Any) -> bool:
    if _has_write_indicator(card):
        return False
    tool_result = _field(card, "tool_result", None)
    meta = (
        cast(Mapping[str, Any], tool_result).get("_meta")
        if isinstance(tool_result, Mapping)
        else None
    )
    return not (isinstance(meta, Mapping) and _has_write_indicator(meta))


def _source_helper_card_id(tool_result: Mapping[str, Any]) -> str | None:
    meta = tool_result.get("_meta")
    if not isinstance(meta, Mapping):
        return None
    source_helper = cast(Mapping[str, Any], meta).get("source_helper")
    if not isinstance(source_helper, Mapping):
        return None
    card_id = cast(Mapping[str, Any], source_helper).get("card_id")
    return card_id if isinstance(card_id, str) else None


def _resolve_page(
    database: sqlite3.Connection,
    card: Any,
    page: StoredPage | Mapping[str, Any] | None,
) -> tuple[str, str, list[str], list[str]] | None:
    page_id = _field(card, "page_id", None)
    if page is not None:
        html_raw = _field(page, "html", None)
        if not isinstance(html_raw, str) or not html_raw:
            return None
        connect_raw = _field(page, "connect_domains", ())
        resource_raw = _field(page, "resource_domains", ())
        uri_raw = _field(page, "uri", None)
        uri = (
            uri_raw
            if isinstance(uri_raw, str) and uri_raw
            else f"ui://helper/{_field(card, 'server', 'app')}/{_field(card, 'tool', 'view')}"
        )
        return (
            uri,
            html_raw,
            [str(each) for each in cast(Sequence[object], connect_raw)],
            [str(each) for each in cast(Sequence[object], resource_raw)],
        )
    if isinstance(page_id, str) and page_id:
        row = database.execute(
            "SELECT uri,html,connect_domains,resource_domains FROM mcp_app_pages WHERE id=?",
            (page_id,),
        ).fetchone()
        if row is not None:
            found_pages = mcp_app_cards.pages(database, [page_id])
            if found_pages:
                found = found_pages[0]
                return (
                    str(row[0]),
                    found.html,
                    list(found.connect_domains),
                    list(found.resource_domains),
                )
    html_inline = _field(card, "html", None)
    if isinstance(html_inline, str) and html_inline:
        connect_raw = _field(card, "connect_domains", ())
        resource_raw = _field(card, "resource_domains", ())
        return (
            f"ui://helper/{_field(card, 'server', 'app')}/{_field(card, 'tool', 'view')}",
            html_inline,
            [str(each) for each in cast(Sequence[object], connect_raw)],
            [str(each) for each in cast(Sequence[object], resource_raw)],
        )
    return None


def _card_identity(card: Any) -> tuple[str, str, str] | None:
    source_card_id = _field(card, "id", None) or _field(card, "card_id", None)
    server = _field(card, "server", None)
    tool = _field(card, "tool", None)
    if all(isinstance(v, str) and v for v in (source_card_id, server, tool)):
        return str(source_card_id), str(server), str(tool)
    return None


def _is_already_bubbled(
    database: sqlite3.Connection,
    parent_session_id: str,
    source_card_id: str,
    bubbled_call_id: str,
) -> bool:
    return any(
        prior.id == source_card_id
        or prior.tool_call_id == bubbled_call_id
        or _source_helper_card_id(prior.tool_result) == source_card_id
        for prior in mcp_app_cards.of_session(database, parent_session_id)
    )


def bubble_helper_mcp_card(
    database: sqlite3.Connection,
    sessions: Any,
    *,
    parent_session_id: str,
    helper_task_id: str,
    card: StoredCard | Mapping[str, Any],
) -> McpAppCardPayload | None:
    """Bubble a strictly read-only MCP App widget from a background helper (`executor` /
    `knowledgeWork`) into `parent_session_id`.

    Returns `None` when the card is write-capable, missing its page, or already bubbled for this
    `card_id` in `parent_session_id`. Preserves `source_helper` metadata inside
    `tool_result["_meta"]["source_helper"]` so the UI renders the quiet `"From helper"` chip.
    """
    helper_kind_raw = _field(card, "helper_kind", "executor")
    helper_kind = helper_kind_raw if isinstance(helper_kind_raw, str) else ""
    identity = _card_identity(card)
    if (
        not parent_session_id
        or not helper_task_id
        or helper_kind not in _ALLOWED_HELPER_KINDS
        or not _is_read_only_card(card)
        or identity is None
    ):
        return None

    source_card_id, server, tool = identity
    bubbled_call_id = f"helper:{helper_task_id}:{source_card_id}"
    if _is_already_bubbled(database, parent_session_id, source_card_id, bubbled_call_id):
        return None

    explicit_page = cast(StoredPage | Mapping[str, Any] | None, _field(card, "page", None))
    resolved_page = _resolve_page(database, card, explicit_page)
    if resolved_page is None:
        return None
    uri, html_text, connect_domains, resource_domains = resolved_page

    connection_raw = _field(card, "connection_id", "helper")
    connection_id = (
        connection_raw if isinstance(connection_raw, str) and connection_raw else "helper"
    )
    tool_input_raw = _field(card, "tool_input", {})
    tool_input = (
        dict(cast(Mapping[str, Any], tool_input_raw)) if isinstance(tool_input_raw, Mapping) else {}
    )
    tool_result_raw = _field(card, "tool_result", {})
    tool_result = (
        dict(cast(Mapping[str, Any], tool_result_raw))
        if isinstance(tool_result_raw, Mapping)
        else {}
    )
    existing_meta = tool_result.get("_meta")
    meta = (
        dict(cast(Mapping[str, Any], existing_meta)) if isinstance(existing_meta, Mapping) else {}
    )
    meta["source_helper"] = {
        "task_id": helper_task_id,
        "kind": helper_kind,
        "card_id": source_card_id,
        "read_only": True,
    }
    tool_result["_meta"] = meta

    now_raw = _field(card, "now", None)
    created_at = float(now_raw) if isinstance(now_raw, (int, float)) else utc_now().timestamp()
    stored = mcp_app_cards.add(
        database,
        session_id=parent_session_id,
        tool_call_id=bubbled_call_id,
        connection_id=connection_id,
        server=server,
        tool=tool,
        uri=uri,
        html=html_text,
        connect_domains=connect_domains,
        resource_domains=resource_domains,
        tool_input=tool_input,
        tool_result=tool_result,
        now=created_at,
    )
    stored_pages = mcp_app_cards.pages(database, [stored.page_id])
    if not stored_pages:
        return None
    payload = McpAppCardPayload(
        card=mcp_app_cards_api.view(stored),
        page=mcp_app_cards_api.page_view(stored_pages[0]),
    )
    if sessions is not None and hasattr(sessions, "publish"):
        sessions.publish(parent_session_id, payload)
    return payload
