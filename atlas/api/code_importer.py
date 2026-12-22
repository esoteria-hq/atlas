"""Read-only scanner and idempotent importer for Claude Code and Codex MCP servers, skills, and
recent chats.

Secrets from local configurations (environment variables and bearer headers) are never returned in
scan results; on import they are registered with the redactor and sealed with `write_private`.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import sqlite3
import tomllib
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import urlsplit, urlunsplit

from atlas import config, paths
from atlas.api.code_git_ops import GitOpError, workspace_identity
from atlas.api.contracts.code_import import (
    CodeImportApplyParams,
    CodeImportApplyResult,
    CodeImportChatItem,
    CodeImportCounts,
    CodeImportErrorCategory,
    CodeImportErrorItem,
    CodeImportMcpItem,
    CodeImportScanResult,
    CodeImportSkillItem,
    CodeImportSource,
    CodeImportSourceFilter,
)
from atlas.credential_values import remember
from atlas.integrations import custom_mcp as custom_mcp_client
from atlas.integrations import mcp_stdio
from atlas.integrations.tokens import (
    CredentialsShut,
    Tokens,
    delete_tokens,
    save_tokens,
    write_private,
)
from atlas.store import code_program_sessions, code_sessions, custom_mcp, sessions
from atlas.store.code_program_sessions import ProgramSession
from atlas.store.code_sessions import DEFAULT_CODE_HARNESS, CodeSession
from atlas.store.db import transaction
from atlas.store.sessions import Message
from atlas.tools.code_skills import (
    _parse_frontmatter,  # pyright: ignore[reportPrivateUsage] - reuses shared SKILL.md parser
)

_MAX_CHATS = 20
_MAX_CHAT_FILES = 200
_MAX_CHAT_BYTES = 4 * 1024 * 1024
_MAX_CHAT_MESSAGES = 200
_MAX_MESSAGE_CHARS = 32_768
_MAX_SKILL_FILES = 64
_MAX_SKILL_BYTES = 8 * 1024 * 1024
_SAFE_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
_SENSITIVE_ARG_RE = re.compile(
    r"^(--?(?:token|api[-_]?key|secret|password|auth(?:orization)?|key)=)(.+)$", re.IGNORECASE
)

type ChatMsg = tuple[Literal["user", "assistant"], str]
type OriginSpec = tuple[CodeImportSource, str, str]

_HARNESS_OF: dict[CodeImportSource, str] = {"claude": "claude_code", "codex": "codex"}


@dataclass(frozen=True)
class ExistingState:
    mcp_names: frozenset[str]
    mcp_urls: frozenset[str]
    mcp_cmds: frozenset[tuple[str, tuple[str, ...]]]
    chat_ids: frozenset[str]

    def has_mcp(
        self,
        name: str,
        transport: Literal["http", "stdio"],
        target: str | tuple[str, tuple[str, ...]],
    ) -> bool:
        if name.strip().casefold() in self.mcp_names:
            return True
        return target in self.mcp_urls if transport == "http" else target in self.mcp_cmds


@dataclass(frozen=True)
class ScannedMcp:
    item: CodeImportMcpItem
    url: str = ""
    command: str = ""
    args: tuple[str, ...] = ()
    env: tuple[tuple[str, str], ...] = ()
    bearer_token: str = ""


@dataclass(frozen=True)
class ScannedSkill:
    item: CodeImportSkillItem
    folder_name: str
    source_dir: Path


@dataclass(frozen=True)
class ScannedChat:
    item: CodeImportChatItem
    external_id: str
    messages: tuple[ChatMsg, ...]


@dataclass(frozen=True)
class ScanSnapshot:
    mcp_servers: tuple[ScannedMcp, ...]
    skills: tuple[ScannedSkill, ...]
    chats: tuple[ScannedChat, ...]
    home: Path
    skills_dest: Path

    def to_result(self) -> CodeImportScanResult:
        return CodeImportScanResult(
            mcp_servers=[e.item for e in self.mcp_servers],
            skills=[e.item for e in self.skills],
            chats=[e.item for e in self.chats],
        )


def _safe_within(root: Path, candidate: Path) -> Path | None:
    try:
        resolved = candidate.resolve(strict=True)
        return resolved if resolved.is_relative_to(root.resolve(strict=True)) else None
    except OSError:
        return None


def _read_mapping(path: Path, *, fmt: Literal["json", "toml"]) -> dict[str, Any] | None:
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw) if fmt == "json" else tomllib.loads(raw)
    except (OSError, ValueError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return None
    return cast(dict[str, Any], data) if isinstance(data, dict) else None


def _sanitize_url(raw_url: str) -> str:
    parts = urlsplit(raw_url.strip())
    if not parts.scheme or not parts.hostname:
        return raw_url.strip()
    netloc = f"{parts.hostname}:{parts.port}" if parts.port else parts.hostname
    return urlunsplit((parts.scheme.lower(), netloc.lower(), parts.path, "", ""))


def _norm_url(raw_url: str) -> str:
    return _sanitize_url(raw_url).rstrip("/").casefold()


def _extract_bearer(entry: Mapping[str, Any]) -> str:
    headers = entry.get("headers") or entry.get("http_headers")
    if isinstance(headers, Mapping):
        for key, val in cast(Mapping[object, object], headers).items():
            if (
                isinstance(key, str)
                and key.casefold() == "authorization"
                and isinstance(val, str)
                and val.strip().lower().startswith("bearer ")
            ):
                return val.strip()[7:].strip()
    return ""


def read_existing_state(database: sqlite3.Connection) -> ExistingState:
    """Query already-imported MCP server keys and external chat ids on the database thread."""
    saved = custom_mcp.listing(database)
    return ExistingState(
        mcp_names=frozenset(i.name.strip().casefold() for i in saved),
        mcp_urls=frozenset(_norm_url(i.url) for i in saved if i.transport == "http" and i.url),
        mcp_cmds=frozenset(
            (i.command.strip(), i.args) for i in saved if i.transport == "stdio" and i.command
        ),
        chat_ids=frozenset(
            f"import:{source}:{conversation}"
            for source, harness in _HARNESS_OF.items()
            for kept, conversation in code_program_sessions.imported(database)
            if kept == harness
        ),
    )


def _parse_mcp_entry(
    name: str, cfg: Mapping[str, Any], origin: OriginSpec, existing: ExistingState
) -> ScannedMcp | None:
    clean = name.strip()
    if not clean:
        return None
    source, label, prefix = origin
    raw_url = cfg.get("url")
    if isinstance(raw_url, str) and (url := raw_url.strip()):
        item = CodeImportMcpItem(
            id=f"{prefix}:mcp:{clean}",
            source=source,
            name=clean,
            transport="http",
            target=_sanitize_url(url),
            origin=label,
            already_imported=existing.has_mcp(clean, "http", _norm_url(url)),
        )
        return ScannedMcp(item=item, url=url, bearer_token=_extract_bearer(cfg))
    raw_cmd = cfg.get("command")
    if not isinstance(raw_cmd, str) or not (command := raw_cmd.strip()):
        return None
    raw_args, raw_env = cfg.get("args"), cfg.get("env")
    args = (
        tuple(str(a) for a in cast(list[object], raw_args) if isinstance(a, (str, int, float)))
        if isinstance(raw_args, list)
        else ()
    )
    env = (
        {
            k.strip(): v
            for k, v in cast(Mapping[object, object], raw_env).items()
            if isinstance(k, str) and k.strip() and isinstance(v, str)
        }
        if isinstance(raw_env, Mapping)
        else {}
    )
    shown = [f"{m.group(1)}***" if (m := _SENSITIVE_ARG_RE.match(a)) else a for a in args]
    target = " ".join([command, *shown])
    item = CodeImportMcpItem(
        id=f"{prefix}:mcp:{clean}",
        source=source,
        name=clean,
        transport="stdio",
        target=target if len(target) <= 120 else target[:117] + "...",
        env_keys=sorted(env),
        origin=label,
        already_imported=existing.has_mcp(clean, "stdio", (command, args)),
    )
    return ScannedMcp(item=item, command=command, args=args, env=tuple(sorted(env.items())))


def _scan_mcp_servers(
    existing: ExistingState,
    *,
    home: Path,
    workspace_root: Path | None,
    source_filter: CodeImportSourceFilter,
) -> tuple[ScannedMcp, ...]:
    specs: list[tuple[Path, Literal["json", "toml"], str, OriginSpec]] = []
    if source_filter in ("all", "claude"):
        cl_h: OriginSpec = ("claude", "~/.claude/settings.json", "claude")
        cl_a: OriginSpec = ("claude", "~/.claude.json", "claude")
        specs.append((home / ".claude/settings.json", "json", "mcpServers", cl_h))
        specs.append((home / ".claude.json", "json", "mcpServers", cl_a))
        if workspace_root and workspace_root.is_dir():
            cl_w: OriginSpec = ("claude", ".mcp.json", "claude-workspace")
            specs.append((workspace_root / ".mcp.json", "json", "mcpServers", cl_w))
    if source_filter in ("all", "codex"):
        cx: OriginSpec = ("codex", "~/.codex/config.toml", "codex")
        specs.append((home / ".codex/config.toml", "toml", "mcp_servers", cx))
    seen: set[str] = set()
    found: list[ScannedMcp] = []
    for path, fmt, key, origin in specs:
        data = _read_mapping(path, fmt=fmt)
        table = data.get(key) if data else None
        if not isinstance(table, Mapping):
            continue
        pairs = sorted(cast(Mapping[object, object], table).items(), key=lambda kv: str(kv[0]))
        for name, cfg in pairs:
            if isinstance(name, str) and isinstance(cfg, Mapping):
                parsed = _parse_mcp_entry(name, cast(Mapping[str, Any], cfg), origin, existing)
                if parsed is not None and parsed.item.id not in seen:
                    seen.add(parsed.item.id)
                    found.append(parsed)
    return tuple(found)


def _existing_skill_keys(dest_dir: Path) -> set[str]:
    keys: set[str] = set()
    if not dest_dir.is_dir():
        return keys
    with contextlib.suppress(OSError):
        for entry in dest_dir.iterdir():
            skill_file = _safe_within(dest_dir, entry / "SKILL.md")
            if skill_file is None or not skill_file.is_file():
                continue
            keys.add(entry.name.casefold())
            with contextlib.suppress(OSError):
                head = skill_file.read_bytes()[:8192].decode("utf-8", "replace")
                if name := _parse_frontmatter(head).get("name"):
                    keys.add(name.strip().casefold())
    return keys


def _scan_skills(
    *, home: Path, skills_dest: Path, source_filter: CodeImportSourceFilter
) -> tuple[ScannedSkill, ...]:
    existing_keys = _existing_skill_keys(skills_dest)
    found: list[ScannedSkill] = []
    roots: tuple[tuple[CodeImportSource, str, str], ...] = (
        ("claude", ".claude", "~/.claude/skills"),
        ("codex", ".codex", "~/.codex/skills"),
    )
    for source, rel, label in roots:
        root = home / rel / "skills"
        if source_filter not in ("all", source) or not root.is_dir():
            continue
        with contextlib.suppress(OSError):
            for entry in sorted(root.iterdir(), key=lambda p: p.name):
                if not _SAFE_SLUG_RE.match(entry.name):
                    continue
                sdir = _safe_within(root, entry)
                sfile = _safe_within(sdir, sdir / "SKILL.md") if sdir and sdir.is_dir() else None
                if sdir is None or sfile is None or not sfile.is_file():
                    continue
                with contextlib.suppress(OSError):
                    front = _parse_frontmatter(sfile.read_bytes()[:8192].decode("utf-8", "replace"))
                    name = (front.get("name") or entry.name).strip() or entry.name
                    desc = " ".join((front.get("description") or "").split())[:240]
                    already = (
                        entry.name.casefold() in existing_keys or name.casefold() in existing_keys
                    )
                    item = CodeImportSkillItem(
                        id=f"{source}:skill:{entry.name}",
                        source=source,
                        name=name,
                        description=desc,
                        origin=label,
                        already_imported=already,
                    )
                    found.append(ScannedSkill(item=item, folder_name=entry.name, source_dir=sdir))
    return tuple(found)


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


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    try:
        text = path.read_bytes()[:_MAX_CHAT_BYTES].decode("utf-8", errors="replace")
    except OSError:
        return []
    records: list[dict[str, Any]] = []
    for line in text.splitlines():
        if stripped := line.strip():
            with contextlib.suppress(ValueError):
                if isinstance(obj := json.loads(stripped), dict):
                    records.append(cast(dict[str, Any], obj))
    return records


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


def _finalize_chat(
    source: CodeImportSource,
    path: Path,
    messages: list[ChatMsg],
    meta: tuple[str, str, str, float | None],
    existing_ids: frozenset[str],
) -> ScannedChat | None:
    if not messages:
        return None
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
    first_user = next((text for role, text in messages if role == "user"), messages[0][1])
    external_id = f"import:{source}:{raw_id}"
    item = CodeImportChatItem(
        id=external_id,
        source=source,
        title=sessions.preview(summary_title or first_user or path.stem) or path.stem,
        workspace_root=ws_dir,
        message_count=len(messages),
        updated_at=latest_ts if latest_ts is not None else mtime,
        already_imported=external_id in existing_ids,
    )
    return ScannedChat(item=item, external_id=external_id, messages=tuple(messages))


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
            if len(messages) >= _MAX_CHAT_MESSAGES:
                break
    return _finalize_chat(
        "claude", path, messages, (raw_id, summary_title, cwd, latest_ts), existing_ids
    )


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
            bucket = events if is_event else primary
            if len(bucket) < _MAX_CHAT_MESSAGES:
                bucket.append(msg)
    return _finalize_chat(
        "codex", path, primary or events, (raw_id, "", cwd, latest_ts), existing_ids
    )


def _scan_chats(
    existing_ids: frozenset[str], *, home: Path, source_filter: CodeImportSourceFilter
) -> tuple[ScannedChat, ...]:
    candidates: list[tuple[float, CodeImportSource, Path]] = []
    roots: tuple[tuple[CodeImportSource, Path], ...] = (
        ("claude", home / ".claude/projects"),
        ("codex", home / ".codex/sessions"),
    )
    for source, root in roots:
        if source_filter not in ("all", source) or not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for fname in filenames:
                if fname.endswith(".jsonl"):
                    full = Path(dirpath) / fname
                    with contextlib.suppress(OSError):
                        if not full.is_symlink():
                            candidates.append((full.stat().st_mtime, source, full))
    candidates.sort(key=lambda e: e[0], reverse=True)

    chats: list[ScannedChat] = []
    seen_ids: set[str] = set()
    for _, source, path in candidates[:_MAX_CHAT_FILES]:
        parsed = (
            _parse_claude_jsonl(path, existing_ids)
            if source == "claude"
            else _parse_codex_jsonl(path, existing_ids)
        )
        if parsed is None or parsed.external_id in seen_ids:
            continue
        seen_ids.add(parsed.external_id)
        chats.append(parsed)
        if len(chats) >= _MAX_CHATS:
            break
    chats.sort(key=lambda e: e.item.updated_at, reverse=True)
    return tuple(chats)


def scan_disk_sources(
    existing: ExistingState,
    *,
    workspace_root: str | Path | None = None,
    source: CodeImportSourceFilter = "all",
    home_dir: Path | None = None,
) -> ScanSnapshot:
    """Pure filesystem scan safe to run in a worker thread without touching SQLite."""
    home = home_dir if home_dir is not None else Path.home()
    dest = paths.skills_dir()
    ws = paths.expand_user_path(workspace_root) if workspace_root else None
    mcps = _scan_mcp_servers(existing, home=home, workspace_root=ws, source_filter=source)
    skills = _scan_skills(home=home, skills_dest=dest, source_filter=source)
    chats = _scan_chats(existing.chat_ids, home=home, source_filter=source)
    return ScanSnapshot(mcps, skills, chats, home, dest)


def scan_code_import(
    database: sqlite3.Connection,
    *,
    workspace_root: str | Path | None = None,
    source: CodeImportSourceFilter = "all",
    home_dir: Path | None = None,
) -> CodeImportScanResult:
    """Scan local Claude Code and Codex configurations and return sanitized contract items."""
    state = read_existing_state(database)
    return scan_disk_sources(
        state, workspace_root=workspace_root, source=source, home_dir=home_dir
    ).to_result()


def _import_one_mcp(database: sqlite3.Connection, entry: ScannedMcp, *, now: float) -> str | None:
    existing = read_existing_state(database)
    key: str | tuple[str, tuple[str, ...]] = (
        _norm_url(entry.url) if entry.item.transport == "http" else (entry.command, entry.args)
    )
    if existing.has_mcp(entry.item.name, entry.item.transport, key):
        return None
    saved: custom_mcp.SavedMcp | None = None
    try:
        if entry.item.transport == "stdio":
            command, args, clean_env = mcp_stdio.validate_command(
                entry.command, entry.args, dict(entry.env)
            )
            for val in clean_env.values():
                remember(val)
            url, auth, env_keys = "", "anonymous", tuple(sorted(clean_env))
        else:
            url = custom_mcp_client.endpoint(entry.url)
            auth = "bearer" if entry.bearer_token else "anonymous"
            if entry.bearer_token:
                remember(entry.bearer_token)
            command, args, clean_env, env_keys = "", (), {}, ()
        with transaction(database):
            saved = custom_mcp.save(
                database,
                name=entry.item.name,
                url=url,
                auth=auth,
                tools=[],
                now=now,
                transport=entry.item.transport,
                command=command,
                args=args,
                env_keys=env_keys,
            )
            if entry.item.transport == "stdio" and clean_env:
                write_private(
                    paths.credentials_dir() / f"{saved.credential_id}.json", {"secrets": clean_env}
                )
            elif entry.item.transport == "http" and entry.bearer_token:
                save_tokens(saved.credential_id, Tokens(entry.bearer_token, "", None, ()))
    except Exception:
        if saved is not None:
            delete_tokens(saved.credential_id)
        raise
    return ""


def _import_one_skill(entry: ScannedSkill, *, skills_dest: Path) -> str | None:
    existing = _existing_skill_keys(skills_dest)
    target_dir = skills_dest / entry.folder_name
    if (
        entry.folder_name.casefold() in existing
        or entry.item.name.casefold() in existing
        or target_dir.exists()
    ):
        return None
    skills_dest.mkdir(parents=True, exist_ok=True)
    files_copied = bytes_copied = 0
    resolved_src = entry.source_dir.resolve(strict=True)
    target_dir.mkdir(parents=True, exist_ok=False)
    try:
        for dirpath, dirnames, filenames in os.walk(resolved_src, followlinks=False):
            dirnames[:] = sorted(
                d
                for d in dirnames
                if not d.startswith(".") and not (Path(dirpath) / d).is_symlink()
            )
            dest_sub = target_dir / Path(dirpath).relative_to(resolved_src)
            dest_sub.mkdir(parents=True, exist_ok=True)
            for fname in sorted(filenames):
                src = Path(dirpath) / fname
                if fname.startswith(".") or src.is_symlink() or not src.is_file():
                    continue
                resolved = src.resolve(strict=True)
                if not resolved.is_relative_to(resolved_src):
                    continue
                files_copied += 1
                bytes_copied += resolved.stat().st_size
                if files_copied > _MAX_SKILL_FILES or bytes_copied > _MAX_SKILL_BYTES:
                    raise ValueError("Skill folder exceeds Atlas's copy limit.")
                shutil.copyfile(resolved, dest_sub / fname)
    except Exception:
        shutil.rmtree(target_dir, ignore_errors=True)
        raise
    return ""


def _import_one_chat(
    database: sqlite3.Connection,
    entry: ScannedChat,
    *,
    now: float,
    fallback_workspace: Path | None,
    home: Path,
) -> str | None:
    if entry.external_id in read_existing_state(database).chat_ids:
        return None
    fallback = (
        str(fallback_workspace.resolve())
        if fallback_workspace and fallback_workspace.is_dir()
        else ""
    )
    chosen = entry.item.workspace_root or fallback or str(home.resolve())
    try:
        ident = workspace_identity(chosen)
        ws_root, branch, repo = ident.root, ident.branch, ident.repo
    except GitOpError:
        ws_root, branch, repo = chosen, "", Path(chosen).name
    session_id = uuid.uuid4().hex
    model = config.language_model().model
    base_time = entry.item.updated_at if entry.item.updated_at > 0 else now
    with transaction(database):
        sessions.create_session(
            database, session_id, source="chat", model=model, now=base_time, surface="code"
        )
        sessions.set_title(database, session_id, entry.item.title, source="derived")
        for idx, (role, content) in enumerate(entry.messages):
            msg = Message(role=role, content=content)
            sessions.add_message(database, session_id, msg, now=base_time + idx * 0.001)
        bound = CodeSession(
            session_id=session_id,
            workspace_root=ws_root,
            branch=branch,
            repo=repo,
            approval_mode="ask",
            updated_at=now,
            harness=DEFAULT_CODE_HARNESS,
        )
        code_sessions.upsert(database, bound)
        # Switched to the program it came from, the chat goes on in its own conversation.
        came_from = ProgramSession(
            _HARNESS_OF[entry.item.source], entry.external_id.split(":", 2)[2], seen_through=0
        )
        code_program_sessions.save(database, session_id, came_from, now=now)
        code_program_sessions.read_everything(database, session_id, came_from.harness, now=now)
    return session_id


def _run_batch[T: (ScannedMcp, ScannedSkill, ScannedChat)](
    category: CodeImportErrorCategory,
    items: tuple[T, ...],
    selected: list[str],
    worker: Callable[[T], str | None],
    *,
    import_all: bool,
) -> tuple[int, int, list[str], list[CodeImportErrorItem]]:
    wanted = set(selected)
    imported = skipped = 0
    created_ids: list[str] = []
    errors: list[CodeImportErrorItem] = []
    for entry in items:
        if not import_all and entry.item.id not in wanted:
            continue
        try:
            outcome = worker(entry)
        except (ValueError, OSError, sqlite3.Error, CredentialsShut) as error:
            errors.append(
                CodeImportErrorItem(id=entry.item.id, category=category, message=str(error))
            )
            continue
        if outcome is None:
            skipped += 1
        else:
            imported += 1
            if outcome:
                created_ids.append(outcome)
    return imported, skipped, created_ids, errors


def apply_scanned_import(
    database: sqlite3.Connection,
    snapshot: ScanSnapshot,
    params: CodeImportApplyParams,
    *,
    now: float,
) -> CodeImportApplyResult:
    """Apply selections from a pre-scanned snapshot on the database thread."""
    fb = paths.expand_user_path(params.workspace_root) if params.workspace_root else None
    all_flag = params.import_all
    im, sm, _, em = _run_batch(
        "mcp",
        snapshot.mcp_servers,
        params.mcp_ids,
        lambda e: _import_one_mcp(database, e, now=now),
        import_all=all_flag,
    )
    is_, ss, _, es = _run_batch(
        "skill",
        snapshot.skills,
        params.skill_ids,
        lambda e: _import_one_skill(e, skills_dest=snapshot.skills_dest),
        import_all=all_flag,
    )
    ic, sc, sids, ec = _run_batch(
        "chat",
        snapshot.chats,
        params.chat_ids,
        lambda e: _import_one_chat(database, e, now=now, fallback_workspace=fb, home=snapshot.home),
        import_all=all_flag,
    )
    return CodeImportApplyResult(
        imported=CodeImportCounts(mcp_servers=im, skills=is_, chats=ic),
        skipped=CodeImportCounts(mcp_servers=sm, skills=ss, chats=sc),
        errors=[*em, *es, *ec],
        imported_session_ids=sids,
    )


def apply_code_import(
    database: sqlite3.Connection,
    params: CodeImportApplyParams,
    *,
    now: float,
    home_dir: Path | None = None,
) -> CodeImportApplyResult:
    """Scan local sources and idempotently import selected items into Atlas."""
    state = read_existing_state(database)
    snap = scan_disk_sources(
        state, workspace_root=params.workspace_root, source=params.source, home_dir=home_dir
    )
    return apply_scanned_import(database, snap, params, now=now)
