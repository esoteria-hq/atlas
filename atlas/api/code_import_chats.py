"""Read-only chat log discovery and parsing for Claude Code, Codex, and Antigravity / Gemini CLI.

Reads strictly bounded windows from local session logs, preserves the most recent 500 messages
with accurate total-message counts, and rejects symlink escapes outside source roots."""

from __future__ import annotations

import contextlib
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, cast

from atlas.api.contracts.code_import import (
    CodeImportChatItem,
    CodeImportSource,
    CodeImportSourceFilter,
)
from atlas.store import sessions

_MAX_CHATS = 20
_MAX_CHAT_FILES = 200
_MAX_CHAT_BYTES = 8 * 1024 * 1024
_HEAD_META_BYTES = 16 * 1024
_MAX_CHAT_MESSAGES = 500
_MAX_MESSAGE_CHARS = 32_768
_MAX_AGY_DIRS = 128
_USER_REQ_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.DOTALL)
_USER_REQ_OPEN_RE = re.compile(r"^\s*<USER_REQUEST>\s*")

type ChatMsg = tuple[Literal["user", "assistant"], str]


@dataclass(frozen=True)
class ScannedChat:
    item: CodeImportChatItem
    external_id: str
    messages: tuple[ChatMsg, ...]


def safe_within(root: Path, candidate: Path) -> Path | None:
    try:
        resolved = candidate.resolve(strict=True)
        return resolved if resolved.is_relative_to(root.resolve(strict=True)) else None
    except OSError:
        return None


def _parse_ts(raw: object) -> float | None:
    if isinstance(raw, (int, float)) and raw > 0:
        return float(raw) / 1000.0 if raw > 1e12 else float(raw)
    if isinstance(raw, str) and (text := raw.strip()):
        text = text[:-1] + "+00:00" if text.endswith("Z") else text
        with contextlib.suppress(ValueError):
            return datetime.fromisoformat(text).timestamp()
    return None


def _extract_text(content: object) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for block in cast(list[object], content):
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, Mapping):
            bmap = cast(Mapping[str, Any], block)
            text = bmap.get("text")
            if isinstance(text, str) and bmap.get("type") in (
                None,
                "text",
                "input_text",
                "output_text",
            ):
                parts.append(text)
    return "\n".join(p.strip() for p in parts if p and p.strip()).strip()


def _parse_jsonl_chunk(raw_text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line in raw_text.splitlines():
        if stripped := line.strip():
            with contextlib.suppress(ValueError):
                if isinstance(obj := json.loads(stripped), dict):
                    records.append(cast(dict[str, Any], obj))
    return records


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read JSONL records within `_MAX_CHAT_BYTES`; for larger files, read head metadata plus the
    tail window so the most recent messages are preserved."""
    try:
        size = path.stat().st_size
        if size <= _MAX_CHAT_BYTES:
            return _parse_jsonl_chunk(path.read_bytes().decode("utf-8", errors="replace"))
        with path.open("rb") as fh:
            head = fh.read(_HEAD_META_BYTES).decode("utf-8", errors="replace")
            fh.seek(max(0, size - _MAX_CHAT_BYTES))
            tail = fh.read(_MAX_CHAT_BYTES).decode("utf-8", errors="replace")
    except OSError:
        return []
    tail_lines = tail.split("\n", 1)[1] if "\n" in tail else ""
    return _parse_jsonl_chunk(head) + _parse_jsonl_chunk(tail_lines)


def _read_json_mapping(path: Path) -> dict[str, Any] | None:
    try:
        raw = path.read_bytes()[:_MAX_CHAT_BYTES].decode("utf-8", errors="replace")
        data = json.loads(raw)
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return cast(dict[str, Any], data) if isinstance(data, dict) else None


def _finalize_chat(
    source: CodeImportSource,
    path: Path,
    messages: list[ChatMsg],
    meta: tuple[str, str, str, float | None],
    existing_ids: frozenset[str],
) -> ScannedChat | None:
    if not messages:
        return None
    total_count = len(messages)
    kept = messages[-_MAX_CHAT_MESSAGES:]
    raw_id, summary_title, cwd, latest_ts = meta
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = 0.0
    ws_dir = ""
    if cwd.strip():
        with contextlib.suppress(OSError):
            if (cand := Path(cwd.strip())).is_dir():
                ws_dir = str(cand.resolve())
    first_user = next((text for role, text in messages if role == "user"), kept[0][1])
    external_id = f"import:{source}:{raw_id}"
    item = CodeImportChatItem(
        id=external_id,
        source=source,
        title=sessions.preview(summary_title or first_user or path.stem) or path.stem,
        workspace_root=ws_dir,
        message_count=len(kept),
        total_message_count=total_count,
        trimmed=total_count > len(kept),
        updated_at=latest_ts if latest_ts is not None else mtime,
        already_imported=external_id in existing_ids,
    )
    return ScannedChat(item=item, external_id=external_id, messages=tuple(kept))


def _parse_claude_jsonl(path: Path, existing_ids: frozenset[str]) -> ScannedChat | None:
    records = _read_jsonl(path)
    if not records:
        return None
    raw_id, cwd, summary_title, latest_ts = path.stem, "", "", None
    messages: list[ChatMsg] = []
    for rec in records:
        if isinstance(sid := rec.get("sessionId"), str) and sid.strip():
            raw_id = sid.strip()
        if not cwd and isinstance(rcwd := rec.get("cwd"), str) and rcwd.strip():
            cwd = rcwd.strip()
        if (ts := _parse_ts(rec.get("timestamp"))) is not None:
            latest_ts = ts if latest_ts is None else max(latest_ts, ts)
        if rec.get("type") == "summary" and isinstance(rec.get("summary"), str):
            summary_title = rec["summary"].strip()
            continue
        if rec.get("isMeta") is True:
            continue
        msg = rec.get("message")
        holder = cast(Mapping[str, Any], msg) if isinstance(msg, Mapping) else rec
        role_raw = holder.get("role")
        if role_raw in ("user", "assistant") and (text := _extract_text(holder.get("content"))):
            messages.append((role_raw, text[:_MAX_MESSAGE_CHARS]))
    return _finalize_chat(
        "claude", path, messages, (raw_id, summary_title, cwd, latest_ts), existing_ids
    )


def _extract_codex_msg(rec: Mapping[str, Any]) -> tuple[ChatMsg | None, bool]:
    rec_type, raw_payload = rec.get("type"), rec.get("payload")
    payload = cast(Mapping[str, Any], raw_payload) if isinstance(raw_payload, Mapping) else None
    if rec_type == "response_item" and payload is not None:
        role = payload.get("role")
        if (
            payload.get("type") == "message"
            and role in ("user", "assistant")
            and (text := _extract_text(payload.get("content")))
        ):
            return (role, text[:_MAX_MESSAGE_CHARS]), False
        return None, False
    if rec_type == "event_msg" and payload is not None:
        ev_type, msg_text = payload.get("type"), payload.get("message")
        if (
            ev_type in ("user_message", "agent_message")
            and isinstance(msg_text, str)
            and (cleaned := msg_text.strip())
        ):
            ev_role: Literal["user", "assistant"] = (
                "user" if ev_type == "user_message" else "assistant"
            )
            return (ev_role, cleaned[:_MAX_MESSAGE_CHARS]), True
        return None, True
    role_raw = rec.get("role")
    if role_raw in ("user", "assistant") and (text := _extract_text(rec.get("content"))):
        return (role_raw, text[:_MAX_MESSAGE_CHARS]), False
    return None, False


def _update_codex_meta(
    rec: Mapping[str, Any], raw_id: str, cwd: str, latest_ts: float | None, stem: str
) -> tuple[str, str, float | None, bool]:
    raw_payload = rec.get("payload")
    is_meta = rec.get("type") == "session_meta" and isinstance(raw_payload, Mapping)
    src = cast(Mapping[str, Any], raw_payload) if is_meta else rec
    if isinstance(cid := src.get("id"), str) and cid.strip() and (is_meta or raw_id == stem):
        raw_id = cid.strip()
    if not cwd and isinstance(ccwd := src.get("cwd"), str) and ccwd.strip():
        cwd = ccwd.strip()
    if (ts := _parse_ts(src.get("timestamp"))) is not None:
        latest_ts = ts if latest_ts is None else max(latest_ts, ts)
    return raw_id, cwd, latest_ts, is_meta


def _parse_codex_jsonl(path: Path, existing_ids: frozenset[str]) -> ScannedChat | None:
    records = _read_jsonl(path)
    if not records:
        return None
    raw_id, cwd, latest_ts = path.stem, "", None
    primary: list[ChatMsg] = []
    events: list[ChatMsg] = []
    for rec in records:
        raw_id, cwd, latest_ts, is_meta = _update_codex_meta(rec, raw_id, cwd, latest_ts, path.stem)
        if is_meta:
            continue
        msg, is_event = _extract_codex_msg(rec)
        if msg is not None:
            (events if is_event else primary).append(msg)
    return _finalize_chat(
        "codex", path, primary or events, (raw_id, "", cwd, latest_ts), existing_ids
    )


def _unwrap_user_request(text: str) -> str:
    if match := _USER_REQ_RE.search(text):
        return match.group(1).strip()
    return _USER_REQ_OPEN_RE.sub("", text).strip()


def _first_nonempty(rec: Mapping[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        if isinstance(val := rec.get(key), str) and val.strip():
            return val.strip()
    return ""


def _extract_agy_msg(rec: Mapping[str, Any]) -> ChatMsg | None:
    source, rtype, role = rec.get("source"), rec.get("type"), rec.get("role")
    is_user = (
        source == "USER_EXPLICIT"
        or rtype == "USER_INPUT"
        or (role == "user" and not rec.get("isMeta"))
    )
    if (
        is_user
        and (raw := _extract_text(rec.get("content") or rec.get("text")))
        and (cleaned := _unwrap_user_request(raw))
    ):
        return ("user", cleaned[:_MAX_MESSAGE_CHARS])
    if (rtype == "PLANNER_RESPONSE" or role in ("assistant", "model")) and (
        raw := _extract_text(rec.get("content") or rec.get("response") or rec.get("text"))
    ):
        return ("assistant", raw[:_MAX_MESSAGE_CHARS])
    return None


def _parse_antigravity_jsonl(path: Path, existing_ids: frozenset[str]) -> ScannedChat | None:
    records = _read_jsonl(path)
    if not records:
        return None
    default_id = (
        path.parents[2].name if path.parent.name == "logs" and len(path.parents) >= 3 else path.stem
    )
    raw_id, cwd, latest_ts = default_id, "", None
    messages: list[ChatMsg] = []
    for rec in records:
        if sid := _first_nonempty(rec, ("conversationId", "sessionId", "conversation_id")):
            raw_id = sid
        if not cwd:
            cwd = _first_nonempty(
                rec, ("cwd", "workspace_root", "workspaceRoot", "working_directory")
            )
        if (ts := _parse_ts(rec.get("created_at") or rec.get("timestamp"))) is not None:
            latest_ts = ts if latest_ts is None else max(latest_ts, ts)
        if msg := _extract_agy_msg(rec):
            messages.append(msg)
    return _finalize_chat("antigravity", path, messages, (raw_id, "", cwd, latest_ts), existing_ids)


def _parse_gemini_json(path: Path, existing_ids: frozenset[str]) -> ScannedChat | None:
    data = _read_json_mapping(path)
    if data is None:
        return None
    raw_id = str(data.get("sessionId") or data.get("id") or path.stem).strip() or path.stem
    cwd = str(data.get("cwd") or data.get("workspaceRoot") or data.get("projectRoot") or "").strip()
    title = str(data.get("title") or data.get("summary") or "").strip()
    latest_ts = _parse_ts(data.get("lastUpdated") or data.get("updatedAt") or data.get("startTime"))
    raw_msgs = data.get("messages")
    if not isinstance(raw_msgs, list):
        return None
    messages: list[ChatMsg] = []
    for entry in cast(list[object], raw_msgs):
        if not isinstance(entry, Mapping):
            continue
        emap = cast(Mapping[str, Any], entry)
        if (ts := _parse_ts(emap.get("timestamp") or emap.get("createdAt"))) is not None:
            latest_ts = ts if latest_ts is None else max(latest_ts, ts)
        kind = str(emap.get("type") or emap.get("role") or "").strip().lower()
        role: Literal["user", "assistant"] | None = (
            "user"
            if kind == "user"
            else ("assistant" if kind in ("gemini", "model", "assistant") else None)
        )
        text = _extract_text(emap.get("content") or emap.get("parts") or emap.get("text"))
        if role is not None and text:
            messages.append((role, text[:_MAX_MESSAGE_CHARS]))
    return _finalize_chat(
        "antigravity", path, messages, (raw_id, title, cwd, latest_ts), existing_ids
    )


def _bounded_dirs(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    dirs: list[tuple[float, Path]] = []
    with contextlib.suppress(OSError):
        for entry in root.iterdir():
            if entry.name.startswith(".") or entry.is_symlink() or not entry.is_dir():
                continue
            with contextlib.suppress(OSError):
                dirs.append((entry.stat().st_mtime, entry))
    dirs.sort(key=lambda item: item[0], reverse=True)
    return [p for _, p in dirs[:_MAX_AGY_DIRS]]


def _antigravity_candidates(home: Path) -> list[tuple[float, CodeImportSource, Path]]:
    found: list[tuple[float, CodeImportSource, Path]] = []
    brain_roots = [
        brain
        for sess_dir in _bounded_dirs(home / ".orca/agy-sessions")
        if (brain := sess_dir / "brain").is_dir() and not brain.is_symlink()
    ]
    brain_roots.extend(
        brain
        for rel in (".gemini/antigravity-cli/brain", ".gemini/antigravity/brain")
        if (brain := home / rel).is_dir() and not brain.is_symlink()
    )
    for brain in brain_roots:
        for conv in _bounded_dirs(brain):
            cand = conv / ".system_generated/logs/transcript.jsonl"
            if not cand.is_symlink() and (safe := safe_within(brain, cand)) and safe.is_file():
                with contextlib.suppress(OSError):
                    found.append((safe.stat().st_mtime, "antigravity", safe))
    gemini_tmp = home / ".gemini/tmp"
    for proj in _bounded_dirs(gemini_tmp):
        chats_dir = proj / "chats"
        if not chats_dir.is_dir() or chats_dir.is_symlink():
            continue
        with contextlib.suppress(OSError):
            for entry in chats_dir.iterdir():
                if (
                    entry.suffix == ".json"
                    and not entry.is_symlink()
                    and (safe := safe_within(gemini_tmp, entry))
                    and safe.is_file()
                ):
                    with contextlib.suppress(OSError):
                        found.append((safe.stat().st_mtime, "antigravity", safe))
    return found


def _walk_jsonl_candidates(
    source: CodeImportSource, root: Path
) -> list[tuple[float, CodeImportSource, Path]]:
    if not root.is_dir():
        return []
    found: list[tuple[float, CodeImportSource, Path]] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for fname in filenames:
            if fname.endswith(".jsonl"):
                full = Path(dirpath) / fname
                with contextlib.suppress(OSError):
                    if not full.is_symlink():
                        found.append((full.stat().st_mtime, source, full))
    return found


def _parse_chat_file(
    source: CodeImportSource, path: Path, existing_ids: frozenset[str]
) -> ScannedChat | None:
    if source == "claude":
        return _parse_claude_jsonl(path, existing_ids)
    if source == "codex":
        return _parse_codex_jsonl(path, existing_ids)
    if path.suffix == ".json":
        return _parse_gemini_json(path, existing_ids)
    return _parse_antigravity_jsonl(path, existing_ids)


def scan_chats(
    existing_ids: frozenset[str], *, home: Path, source_filter: CodeImportSourceFilter
) -> tuple[ScannedChat, ...]:
    """Scan local Claude Code, Codex, and Antigravity / Gemini CLI chat logs safely."""
    candidates: list[tuple[float, CodeImportSource, Path]] = []
    if source_filter in ("all", "claude"):
        candidates.extend(_walk_jsonl_candidates("claude", home / ".claude/projects"))
    if source_filter in ("all", "codex"):
        candidates.extend(_walk_jsonl_candidates("codex", home / ".codex/sessions"))
    if source_filter in ("all", "antigravity"):
        candidates.extend(_antigravity_candidates(home))
    candidates.sort(key=lambda e: e[0], reverse=True)

    chats: list[ScannedChat] = []
    seen_ids: set[str] = set()
    for _, source, path in candidates[:_MAX_CHAT_FILES]:
        parsed = _parse_chat_file(source, path, existing_ids)
        if parsed is None or parsed.external_id in seen_ids:
            continue
        seen_ids.add(parsed.external_id)
        chats.append(parsed)
        if len(chats) >= _MAX_CHATS:
            break
    chats.sort(key=lambda e: e.item.updated_at, reverse=True)
    return tuple(chats)
