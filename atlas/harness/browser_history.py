"""Opt-in browser history projections preserve original evidence and the freshest page states."""

import json
import logging
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any, cast

from atlas.browser_state import browser_tools
from atlas.source_evidence import FROM_THE_WEB
from atlas.source_refs import capture_sources
from atlas.store import saved_results
from atlas.store.sessions import Message, find_session
from atlas.tool_names import current_name

logger = logging.getLogger(__name__)


def enabled(connection: sqlite3.Connection, session_id: str) -> bool:
    """The trial recorded with this session's frozen prompt, stable until its next rebuild."""
    session = find_session(connection, session_id)
    return session is not None and "browser_history_compaction" in (
        session.prompt_version or ""
    ).split("+")


def for_request(
    session_id: str,
    history: Sequence[Message],
    *,
    now: float,
    recorded: Mapping[str, str],
) -> list[Message]:
    """Project only older large page snapshots; original stored messages stay readable.

    Keep at least the latest two page observations whole. Older snapshots change in batches of
    four so a trial can measure both smaller context and the cost of prefix-cache invalidation.
    Outcomes and source metadata remain evidence; uncertain/pending results never compact.
    Already-pruned general-compression output and recorded exact outcomes take precedence.
    """
    candidates = [
        (index, payload)
        for index, message in enumerate(history)
        if message.tool_call_id not in recorded and (payload := _page(message)) is not None
    ]
    count = max(0, (len(candidates) - 2) // 4 * 4)
    projected = list(history)
    for index, payload in candidates[:count]:
        message = history[index]
        text = _retained(session_id, message, payload, now=now)
        if text is not None:
            projected[index] = replace(message, api_content=text)
    return projected


def pruned_result(session_id: str, message: Message, *, now: float) -> str | None:
    """Preserve browser outcomes during general pruning; protected/non-page results stay whole."""
    payload = _page(message)
    return _retained(session_id, message, payload, now=now) if payload is not None else None


def _retained(
    session_id: str, message: Message, payload: dict[str, Any], *, now: float
) -> str | None:
    try:
        with capture_sources(initial=message.source_refs):
            saved = saved_results.save(
                session_id, f"browser observation {message.tool_call_id}", message.content, now=now
            )
    except OSError:
        logger.warning("Could not retain browser observation %s", message.tool_call_id)
        return None
    compacted = {
        **payload,
        "snapshot": "",
        "untrusted": FROM_THE_WEB,
        "history": {
            "historical": True,
            "original": f"saved/{saved.name}.txt",
            "detail": "Earlier page observation; reread original facts when needed. "
            "Use fresh browser observations for actionable references.",
        },
    }
    compacted.pop("browser_state", None)
    text = json.dumps(compacted, ensure_ascii=False)
    sent = message.content if message.api_content is None else message.api_content
    return text if len(text) < len(sent) // 2 else None


def _page(message: Message) -> dict[str, Any] | None:
    if message.role != "tool" or current_name(message.tool_name or "") not in browser_tools():
        return None
    text = message.content if message.api_content is None else message.api_content
    try:
        payload = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(payload, dict):
        return None
    payload = cast(dict[str, Any], payload)
    if payload.get("error") or payload.get("uncertain"):
        return None
    dialog = payload.get("dialog")
    if isinstance(dialog, dict) and cast(dict[str, Any], dialog).get("state") in {
        "pending",
        "unknown",
    }:
        return None
    snapshot = payload.get("snapshot")
    return payload if isinstance(snapshot, str) and len(snapshot) >= 2000 else None
