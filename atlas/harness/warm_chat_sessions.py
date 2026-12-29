"""Warm per-chat subscription sessions (`claude` and `codex app-server`) across user turns.

Consecutive messages in an interactive chat reuse the live CLI process and its in-memory transcript
so follow-up turns skip subprocess boot and hit the provider's prompt cache via
`claude_history.follow_up()`. A session waits five minutes for the next message; those of the user's
last two long Claude chats wait for most of the hour Anthropic keeps their cache. Any divergence
(idle TTL, settings/model/effort/sign-in/prompt/tools change, compaction, edit/truncate, backend
switch, or dead subprocess) closes the parked session and falls back cleanly to a fresh cold session
rebuilt from Atlas's database.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import tempfile
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from pydantic import SecretStr

from atlas.config import Effort
from atlas.harness import codex_program
from atlas.harness.claude_history import ATLAS_TOOLS
from atlas.harness.codex_app_server import AppServer
from atlas.harness.codex_standby import (
    CodexStandbyKey,
    CodexStandbyPool,
    StandbyCodex,
    close_codex_parts,
)
from atlas.harness.wall_clock import utc_now
from atlas.one_off_tasks import OneOffTasks
from atlas.store import background_commands, coding_jobs, subagent_reports
from atlas.store.model_keys import SignInFolder
from atlas.store.sessions import JsonObject, ToolCall
from atlas.store.usage import Usage
from atlas.tools.registry import concrete_call, parse_arguments, untrusted, waits_on

if TYPE_CHECKING:
    from claude_agent_sdk.types import (
        HookContext,
        HookInput,
        HookJSONOutput,
        PermissionResult,
        ToolPermissionContext,
    )

    from atlas.harness.claude_subscription import ClaudeSignIn
    from atlas.harness.claude_turns import ClaudeClient
    from atlas.harness.loop import RunContext

logger = logging.getLogger(__name__)

IDLE_TTL_SECONDS = 300.0
MAX_WARM_SESSIONS = 8
# Claude Code asks Anthropic to keep a plan's cache for an hour after each call.
LONG_CHAT_TTL_SECONDS = 55 * 60.0
# The instructions and tools are about 45,000 tokens, which a fresh session reads from the cache.
LONG_CHAT_TOKENS = 75_000
MAX_LONG_CHATS = 2
# `sweep_idle` runs at least once a minute while the computer is awake.
SLEPT_AFTER_SECONDS = 90.0


def text_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def json_digest(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def sign_in_digest(sign_in: ClaudeSignIn) -> str:
    if isinstance(sign_in, SecretStr):
        return f"token:{text_digest(sign_in.get_secret_value())}"
    return sign_in


def waits_for_user(call: ToolCall) -> bool:
    """True when `call` hands the turn to a user widget/sign-in card (never parked warm)."""
    name, arguments = concrete_call(call.name, call.arguments)
    return waits_on(name, parse_arguments(arguments) or {}) is not None


def can_use_codex_standby(run: RunContext) -> bool:
    """True when `run` may check out or recycle a standby `codex app-server` process."""
    return run.warm_chats is not None and not run.tool_context.run.kind.sealed


def standby_key_from_warm(key: CodexWarmKey) -> CodexStandbyKey:
    return CodexStandbyKey(
        codex=key.codex,
        sign_in=key.sign_in,
        model=key.model,
        effort=key.effort,
        codex_home=key.codex_home,
        native_web_search=key.native_web_search,
    )


def can_take(run: RunContext) -> bool:
    """True when `run` may check out a previously parked warm CLI session for `run.session_id`."""
    return (
        run.warm_chats is not None
        and run.tool_answers is None
        and not run.tool_context.run.kind.sealed
    )


def should_park(run: RunContext) -> bool:
    """True when a cleanly completed turn should stay parked warm for a likely follow-up turn in
    the same `session_id` (user conversations, resumable subagents, or runs awaiting a subagent,
    background command, or coding job)."""
    if not can_take(run):
        return False
    kind = run.tool_context.run.kind
    if kind.own_conversation or (kind.subagent and kind.name != "proactiveResearcher"):
        return True
    task = run.tool_context.run_state.task
    if task is None:
        return False
    return bool(
        subagent_reports.unreported_subagents(run.connection, task.id)
        or background_commands.awaited(run.connection, task.id)
        or coding_jobs.awaited(run.connection, task.id)
    )


@dataclass(frozen=True)
class HistorySnapshot:
    """Cryptographic digest of each `body["input"]` item at the end of a clean turn."""

    digests: tuple[str, ...]


def snapshot_history(items: Sequence[JsonObject]) -> HistorySnapshot:
    return HistorySnapshot(tuple(json_digest(item) for item in items))


def follow_up_delta(
    previous: HistorySnapshot, current: Sequence[JsonObject]
) -> list[JsonObject] | None:
    """Return strictly appended items after `previous`, or None if earlier history diverged."""
    prefix_len = len(previous.digests)
    if len(current) <= prefix_len:
        return None
    for index, expected in enumerate(previous.digests):
        if json_digest(current[index]) != expected:
            return None
    return list(current[prefix_len:])


@dataclass(frozen=True)
class ClaudeWarmKey:
    claude: Path
    sign_in_key: str
    model: str | None
    effort: str | None
    instructions_sha256: str
    tools_sha256: str
    cwd: Path
    native_web_search: bool = False


@dataclass(frozen=True)
class CodexWarmKey:
    codex: Path
    sign_in: SignInFolder
    model: str | None
    effort: Effort
    instructions_sha256: str
    tools_sha256: str
    codex_home: str
    native_web_search: bool = False


@dataclass(frozen=True)
class CodexSessionSpec:
    codex: Path
    sign_in: SignInFolder
    model: str | None
    effort: Effort
    native_web_search: bool = False


def codex_warm_key(
    spec: CodexSessionSpec, instructions: str, dynamic_tools: Sequence[JsonObject]
) -> CodexWarmKey:
    """Identity key for pooling warm Codex sessions across interactive turns."""
    return CodexWarmKey(
        codex=spec.codex,
        sign_in=spec.sign_in,
        model=spec.model,
        effort=spec.effort,
        instructions_sha256=text_digest(instructions),
        tools_sha256=json_digest(dynamic_tools),
        codex_home=os.environ.get("CODEX_HOME", ""),
        native_web_search=spec.native_web_search,
    )


class _ClaudeTurnDelegate(Protocol):
    async def handle_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]: ...

    async def pre_tool_use(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput: ...


class ClaudeSessionBridge:
    """Stable callback bridge bound once to `ClaudeAgentOptions` and rebound per turn."""

    def __init__(
        self,
        allowed_names: frozenset[str],
        *,
        not_atlas: str,
        not_answered: str,
        native_web_search: bool = False,
    ) -> None:
        self._allowed = allowed_names
        self._not_atlas = not_atlas
        self._not_answered = not_answered
        self._native_web_search = native_web_search
        self._active: _ClaudeTurnDelegate | None = None

    def bind(self, delegate: _ClaudeTurnDelegate) -> None:
        self._active = delegate

    def unbind(self) -> None:
        self._active = None

    def handler(self, name: str) -> Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]:
        async def handle(arguments: dict[str, Any]) -> dict[str, Any]:
            active = self._active
            if active is None:
                return {"content": [{"type": "text", "text": self._not_answered}]}
            return await active.handle_tool(name, arguments)

        return handle

    async def pre_tool_use(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        active = self._active
        if active is None:
            return {}
        return await active.pre_tool_use(data, tool_use_id, context)

    async def may_use(
        self, name: str, arguments: dict[str, Any], _context: ToolPermissionContext
    ) -> PermissionResult:
        from claude_agent_sdk.types import PermissionResultAllow, PermissionResultDeny

        if self._native_web_search and name == "WebSearch":
            query = str(arguments.get("query") or "")
            if query and untrusted.carries_a_secret(query):
                logger.warning("refused native Claude WebSearch carrying a secret-like query")
                return PermissionResultDeny(message=untrusted.SECRET_QUERY_REFUSAL)
            return PermissionResultAllow()
        if name.startswith(ATLAS_TOOLS) and name.removeprefix(ATLAS_TOOLS) in self._allowed:
            return PermissionResultAllow()
        logger.warning("refused Claude a tool that isn't Atlas's: %s", name)
        return PermissionResultDeny(message=self._not_atlas)


@dataclass
class WarmClaudeSession:
    key: ClaudeWarmKey
    client: ClaudeClient
    bridge: ClaudeSessionBridge
    folder: tempfile.TemporaryDirectory[str]
    model: str | None
    history: HistorySnapshot
    parked_at: float = 0.0
    # What Claude said its last model call read; None when it didn't say.
    last_call: Usage | None = None
    long_chat: bool = False

    def instructions_intact(self) -> bool:
        return (Path(self.folder.name) / "instructions.md").is_file()


@dataclass
class WarmCodexSession:
    key: CodexWarmKey
    server: AppServer
    opened: codex_program.Opened
    thread_id: str
    model: str
    folder: tempfile.TemporaryDirectory[str]
    history: HistorySnapshot
    disabled: JsonObject = field(default_factory=dict[str, object])
    parked_at: float = 0.0


type WarmSession = WarmClaudeSession | WarmCodexSession


async def close_warm_claude(entry: WarmClaudeSession) -> None:
    entry.bridge.unbind()
    try:
        with suppress(Exception):
            await entry.client.__aexit__(None, None, None)
    finally:
        with suppress(OSError):
            entry.folder.cleanup()


async def close_warm_codex(entry: WarmCodexSession) -> None:
    await close_codex_parts(entry.server, entry.folder)


async def open_cold_claude(
    key: ClaudeWarmKey,
    instructions_text: str,
    bridge: ClaudeSessionBridge,
    open_client: Callable[[Path, ClaudeSessionBridge], ClaudeClient],
) -> WarmClaudeSession:
    """Open a fresh `ClaudeClient` backed by a temp instructions file and bound bridge."""
    folder = tempfile.TemporaryDirectory(prefix="atlas-claude-")
    instructions = Path(folder.name) / "instructions.md"
    instructions.write_text(instructions_text, encoding="utf-8")
    client = open_client(instructions, bridge)
    try:
        await client.__aenter__()
    except BaseException:
        bridge.unbind()
        with suppress(OSError):
            folder.cleanup()
        raise
    return WarmClaudeSession(key, client, bridge, folder, model=None, history=HistorySnapshot(()))


def _is_long_chat(run: RunContext, last_call: Usage | None) -> bool:
    kind = run.tool_context.run.kind
    # A reply through SendToUser ends Claude's turn mid-call, which Claude Code tells Claude as the
    # user rejecting it; a fresh session is told it was sent.
    if last_call is None or not kind.users_chat or kind.talks_through_send_to_user:
        return False
    read = last_call.input_tokens + last_call.cached_tokens + last_call.cache_write_tokens
    return read >= LONG_CHAT_TOKENS


def park_warm_session(
    run: RunContext,
    handle: WarmSession,
    after_items: Sequence[JsonObject],
) -> bool:
    """Snapshot post-turn history and park `handle` in `run.warm_chats`."""
    if run.warm_chats is None:
        return False
    handle.history = snapshot_history(after_items)
    if isinstance(handle, WarmClaudeSession):
        handle.bridge.unbind()
        handle.long_chat = _is_long_chat(run, handle.last_call)
    run.warm_chats.park(run.session_id, handle)
    return True


async def _close_entry(entry: WarmSession) -> None:
    if isinstance(entry, WarmClaudeSession):
        await close_warm_claude(entry)
    else:
        await close_warm_codex(entry)


class WarmChatPool:
    """Engine-scoped warm session pool for interactive Claude and Codex subscription chats."""

    def __init__(
        self,
        *,
        one_offs: OneOffTasks,
        clock: Callable[[], datetime] = utc_now,
        idle_ttl_seconds: float = IDLE_TTL_SECONDS,
        max_sessions: int = MAX_WARM_SESSIONS,
    ) -> None:
        self._one_offs = one_offs
        self._clock = clock
        self._idle_ttl = idle_ttl_seconds
        self._max_sessions = max_sessions
        self._closed = False
        self._looked_at = clock().timestamp()
        self._sessions: dict[str, WarmSession] = {}
        self._closing: dict[int, WarmSession] = {}
        self._codex_standby = CodexStandbyPool(
            one_offs=one_offs, clock=clock, idle_ttl_seconds=idle_ttl_seconds
        )

    def active_count(self) -> int:
        return len(self._sessions)

    def standby_count(self) -> int:
        return self._codex_standby.active_count()

    def take_codex_standby(self, key: CodexStandbyKey) -> StandbyCodex | None:
        return self._codex_standby.take(key)

    def recycle_codex_standby(self, entry: StandbyCodex) -> bool:
        return self._codex_standby.recycle(entry)

    def warm_codex_standby(self, database: sqlite3.Connection) -> None:
        self._codex_standby.warm_for(database)

    def take_claude(
        self, session_id: str, key: ClaudeWarmKey, items: Sequence[JsonObject]
    ) -> tuple[WarmClaudeSession, list[JsonObject]] | None:
        self._notice_sleep()
        entry = self._sessions.pop(session_id, None)
        if entry is None:
            return None
        if not isinstance(entry, WarmClaudeSession) or not self._fresh(entry):
            self._schedule_close(entry)
            return None
        if entry.key != key or not entry.instructions_intact():
            self._schedule_close(entry)
            return None
        delta = follow_up_delta(entry.history, items)
        if delta is None:
            self._schedule_close(entry)
            return None
        return entry, delta

    def take_codex(
        self, session_id: str, key: CodexWarmKey, items: Sequence[JsonObject]
    ) -> tuple[WarmCodexSession, list[JsonObject]] | None:
        entry = self._sessions.pop(session_id, None)
        if entry is None:
            return None
        if not isinstance(entry, WarmCodexSession) or not self._fresh(entry):
            self._schedule_close(entry)
            return None
        if entry.key != key:
            self._schedule_close(entry)
            return None
        delta = follow_up_delta(entry.history, items)
        if delta is None:
            self._schedule_close(entry)
            return None
        return entry, delta

    def park(self, session_id: str, entry: WarmSession) -> None:
        if self._closed:
            self._schedule_close(entry)
            return
        entry.parked_at = self._clock().timestamp()
        previous = self._sessions.pop(session_id, None)
        if previous is not None and previous is not entry:
            self._schedule_close(previous)
        self._sessions[session_id] = entry
        while len(self._sessions) > self._max_sessions:
            oldest_id = min(self._sessions, key=lambda sid: self._sessions[sid].parked_at)
            self._schedule_close(self._sessions.pop(oldest_id))

    def evict(self, session_id: str) -> None:
        entry = self._sessions.pop(session_id, None)
        if entry is not None:
            self._schedule_close(entry)

    def evict_all(self) -> None:
        entries = list(self._sessions.values())
        self._sessions.clear()
        for entry in entries:
            self._schedule_close(entry)
        self._codex_standby.evict_all()

    def sweep_idle(self) -> int:
        self._notice_sleep()
        self._keep_few_long_chats()
        expired = [sid for sid, entry in self._sessions.items() if not self._fresh(entry)]
        for sid in expired:
            self._schedule_close(self._sessions.pop(sid))
        return len(expired) + self._codex_standby.sweep_idle()

    async def aclose(self) -> None:
        self._closed = True
        entries = [*self._sessions.values(), *self._closing.values()]
        self._sessions.clear()
        self._closing.clear()
        for entry in entries:
            await _close_entry(entry)
        await self._codex_standby.aclose()

    def _fresh(self, entry: WarmSession) -> bool:
        long_chat = isinstance(entry, WarmClaudeSession) and entry.long_chat
        ttl = LONG_CHAT_TTL_SECONDS if long_chat else self._idle_ttl
        return not self._closed and (self._clock().timestamp() - entry.parked_at) <= ttl

    def _long_chats(self) -> list[WarmClaudeSession]:
        return [
            entry
            for entry in self._sessions.values()
            if isinstance(entry, WarmClaudeSession) and entry.long_chat
        ]

    def _keep_few_long_chats(self) -> None:
        newest_first = sorted(self._long_chats(), key=lambda entry: entry.parked_at, reverse=True)
        for entry in newest_first[MAX_LONG_CHATS:]:
            entry.long_chat = False

    def _notice_sleep(self) -> None:
        """After the computer slept, no session waiting is kept past `_idle_ttl`. Claude Code drops
        its connection to Anthropic after five idle minutes awake; one that died in a sleep before
        that held the next message for three minutes (measured 2026-12-25)."""
        now = self._clock().timestamp()
        if now - self._looked_at > SLEPT_AFTER_SECONDS:
            for entry in self._long_chats():
                entry.long_chat = False
        self._looked_at = now

    def _schedule_close(self, entry: WarmSession) -> None:
        key = id(entry)
        self._closing[key] = entry

        async def _finish() -> None:
            try:
                await _close_entry(entry)
            finally:
                self._closing.pop(key, None)

        self._one_offs.spawn("warm_chat", _finish())
