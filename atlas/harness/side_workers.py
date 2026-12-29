"""Warm side-call workers for subscription plans (`claude` and `codex app-server`).

Lightweight side calls (chat titles and live status lines) otherwise pay subprocess boot, RPC
handshakes, and synchronous teardown on every call. This pool keeps at most one pre-connected
Claude slot per fast scope (max 2) and one persistent Codex app-server, all tracked under the
engine's `OneOffTasks` owner and torn down cleanly on `aclose()`.
"""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import logging
import sqlite3
import tempfile
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import SecretStr

from atlas import config
from atlas.config import Effort
from atlas.harness import (
    claude_subscription,
    codex_app_server,
    codex_program,
    codex_subscription,
    subscription_choice,
)
from atlas.harness.codex_app_server import AppServer, CodexBroke, Connection
from atlas.harness.codex_turns import refused_words
from atlas.harness.fast_side_calls import CLAUDE_FAST_MODEL
from atlas.harness.model_errors import YourKeyNeeded
from atlas.harness.wall_clock import utc_now
from atlas.one_off_tasks import OneOffTasks
from atlas.store import model_keys
from atlas.store.model_keys import SignInFolder
from atlas.store.sessions import JsonObject
from atlas.store.usage import Usage

if TYPE_CHECKING:
    from claude_agent_sdk import ClaudeAgentOptions
    from openai import AsyncOpenAI

    from atlas.harness.claude_subscription import ClaudeSignIn
    from atlas.harness.claude_turns import ClaudeClient
    from atlas.harness.openai_transport import OpenAITransport

logger = logging.getLogger(__name__)

IDLE_TTL_SECONDS = 300.0
_MAX_CLAUDE_SLOTS = 4
_MAX_CODEX_IDLE_PER_SCOPE = 2


@dataclass(frozen=True)
class ClaudeSlotKey:
    claude: Path
    sign_in_key: str
    model: str | None
    effort: Effort
    instructions_sha256: str
    schema_json: str | None


@dataclass(frozen=True)
class CodexSlotKey:
    codex: Path
    sign_in: SignInFolder
    model: str | None
    effort: Effort
    scope: str = "title"


@dataclass
class _WarmClaude:
    key: ClaudeSlotKey
    client: ClaudeClient
    folder: tempfile.TemporaryDirectory[str]
    warmed_at: float


@dataclass
class _WarmCodex:
    key: CodexSlotKey
    server: AppServer
    opened: codex_program.Opened
    disabled: JsonObject
    folder: tempfile.TemporaryDirectory[str]
    used_at: float


@dataclass
class _CodexSlot:
    idle: list[_WarmCodex] = field(default_factory=list[_WarmCodex])


def _sign_in_key(sign_in: ClaudeSignIn) -> str:
    if isinstance(sign_in, SecretStr):
        digest = hashlib.sha256(sign_in.get_secret_value().encode("utf-8")).hexdigest()
        return f"token:{digest}"
    return sign_in


def claude_slot_key(
    claude: Path,
    sign_in: ClaudeSignIn,
    *,
    model: str | None,
    effort: Effort,
    prompt: tuple[str, JsonObject | None],
) -> ClaudeSlotKey:
    instructions, schema = prompt
    instructions_sha = hashlib.sha256(instructions.encode("utf-8")).hexdigest()
    schema_str = None if schema is None else json.dumps(schema, sort_keys=True)
    return ClaudeSlotKey(
        claude=claude,
        sign_in_key=_sign_in_key(sign_in),
        model=model,
        effort=effort,
        instructions_sha256=instructions_sha,
        schema_json=schema_str,
    )


type ClaudeOptionsFactory = Callable[[Path], ClaudeAgentOptions]
type CodexTurnRunner = Callable[
    [codex_program.Opened, JsonObject], Awaitable[tuple[str, str, Usage]]
]


class SideCallPool:
    """Engine-scoped warm worker pool for fast Claude and Codex subscription side calls."""

    def __init__(
        self,
        *,
        one_offs: OneOffTasks,
        clock: Callable[[], datetime] = utc_now,
        idle_ttl_seconds: float = IDLE_TTL_SECONDS,
    ) -> None:
        self._one_offs = one_offs
        self._clock = clock
        self._idle_ttl = idle_ttl_seconds
        self._closed = False
        self._claude_idle: dict[ClaudeSlotKey, _WarmClaude] = {}
        self._claude_warming: dict[ClaudeSlotKey, asyncio.Future[_WarmClaude | None]] = {}
        self._codex_slots: dict[str, _CodexSlot] = {}

    def transport(
        self,
        openai: AsyncOpenAI | None,
        *,
        model: str,
        profile: str,
        database: sqlite3.Connection,
        side_slot: bool = True,
    ) -> OpenAITransport:
        from atlas.harness.openai_transport import OpenAITransport

        return OpenAITransport(
            openai,
            model=model,
            profile=profile,
            database=database,
            clock=self._clock,
            side_pool=self,
            side_slot=side_slot,
        )

    async def acquire_claude(
        self,
        key: ClaudeSlotKey,
        *,
        instructions: str,
        options_factory: ClaudeOptionsFactory,
    ) -> tuple[ClaudeClient, tempfile.TemporaryDirectory[str], bool]:
        """Return a connected Claude client (warm when ready, else freshly connected)."""
        now = self._clock().timestamp()
        slot = self._claude_idle.pop(key, None)
        if slot is not None:
            if now - slot.warmed_at <= self._idle_ttl:
                return slot.client, slot.folder, True
            self._schedule_claude_close(slot.client, slot.folder)

        warming = self._claude_warming.get(key)
        if warming is not None:
            await _await_warming(warming)
            slot = self._claude_idle.pop(key, None)
            if slot is not None and self._clock().timestamp() - slot.warmed_at <= self._idle_ttl:
                return slot.client, slot.folder, True
            if slot is not None:
                self._schedule_claude_close(slot.client, slot.folder)

        client, folder = await self._connect_claude(instructions, options_factory)
        return client, folder, False

    def release_claude(
        self,
        key: ClaudeSlotKey,
        client: ClaudeClient,
        folder: tempfile.TemporaryDirectory[str],
        *,
        warm_spec: tuple[str, ClaudeOptionsFactory] | None,
    ) -> None:
        """Close the used Claude client off the hot path and optionally pre-warm the next slot."""
        self._schedule_claude_close(client, folder)
        if warm_spec is not None and not self._closed:
            instructions, options_factory = warm_spec
            self.schedule_claude_warm(
                key, instructions=instructions, options_factory=options_factory
            )

    def schedule_claude_warm(
        self,
        key: ClaudeSlotKey,
        *,
        instructions: str,
        options_factory: ClaudeOptionsFactory,
    ) -> None:
        """Pre-connect one fresh Claude client for `key` in the background."""
        if self._closed or key in self._claude_idle or key in self._claude_warming:
            return
        loop = asyncio.get_running_loop()
        ready: asyncio.Future[_WarmClaude | None] = loop.create_future()
        self._claude_warming[key] = ready
        self._one_offs.spawn(
            "side_worker",
            self._warm_claude(key, instructions, options_factory, ready),
        )

    async def _warm_claude(
        self,
        key: ClaudeSlotKey,
        instructions: str,
        options_factory: ClaudeOptionsFactory,
        ready: asyncio.Future[_WarmClaude | None],
    ) -> None:
        slot: _WarmClaude | None = None
        try:
            if self._closed:
                return
            client, folder = await self._connect_claude(instructions, options_factory)
            if self._closed:
                await _close_claude_now(client, folder)
                return
            self._evict_oldest_claude_if_full(excluding=key)
            slot = _WarmClaude(key, client, folder, self._clock().timestamp())
            previous = self._claude_idle.pop(key, None)
            self._claude_idle[key] = slot
            if previous is not None:
                await _close_claude_now(previous.client, previous.folder)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug("background Claude side-worker warmup failed", exc_info=True)
        finally:
            if self._claude_warming.get(key) is ready:
                del self._claude_warming[key]
            if not ready.done():
                ready.set_result(slot)

    async def _connect_claude(
        self, instructions: str, options_factory: ClaudeOptionsFactory
    ) -> tuple[ClaudeClient, tempfile.TemporaryDirectory[str]]:
        from atlas.harness import claude_turns

        folder = tempfile.TemporaryDirectory(prefix="atlas-claude-")
        instructions_path = Path(folder.name) / "instructions.md"
        instructions_path.write_text(instructions, encoding="utf-8")
        client = claude_turns.open_session(options_factory(instructions_path))
        try:
            await client.__aenter__()
        except BaseException:
            with suppress(Exception):
                await client.__aexit__(None, None, None)
            folder.cleanup()
            raise
        return client, folder

    def _evict_oldest_claude_if_full(self, *, excluding: ClaudeSlotKey) -> None:
        while len(self._claude_idle) >= _MAX_CLAUDE_SLOTS:
            candidates = [slot for k, slot in self._claude_idle.items() if k != excluding]
            if not candidates:
                return
            oldest = min(candidates, key=lambda item: item.warmed_at)
            del self._claude_idle[oldest.key]
            self._schedule_claude_close(oldest.client, oldest.folder)

    def _schedule_claude_close(
        self, client: ClaudeClient, folder: tempfile.TemporaryDirectory[str]
    ) -> None:
        self._one_offs.spawn("side_worker", _close_claude_now(client, folder))

    async def run_codex_turn(
        self,
        key: CodexSlotKey,
        *,
        runner: CodexTurnRunner,
    ) -> tuple[str, str, Usage]:
        """Run one ephemeral turn on a scope-isolated warm `codex app-server`. Concurrent turns
        never serialize behind a single lock: each borrows an idle warm server or starts one in
        parallel, retrying once if a reused server died."""
        slot = self._codex_slot(key.scope)
        warm, reused = await self._acquire_codex(slot, key)
        try:
            result = await runner(warm.opened, warm.disabled)
        except (CodexBroke, OSError):
            await _close_codex_parts_now(warm.server, warm.folder)
            if not reused:
                raise
            warm = await self._start_codex(key)
            try:
                result = await runner(warm.opened, warm.disabled)
            except BaseException:
                await _close_codex_parts_now(warm.server, warm.folder)
                raise
        except BaseException:
            await _close_codex_parts_now(warm.server, warm.folder)
            raise
        self._release_codex(slot, warm)
        return result

    def _codex_slot(self, scope: str) -> _CodexSlot:
        slot = self._codex_slots.get(scope)
        if slot is None:
            slot = _CodexSlot()
            self._codex_slots[scope] = slot
        return slot

    async def _acquire_codex(self, slot: _CodexSlot, key: CodexSlotKey) -> tuple[_WarmCodex, bool]:
        now = self._clock().timestamp()
        while slot.idle:
            warm = slot.idle.pop()
            if warm.key == key and now - warm.used_at <= self._idle_ttl and not self._closed:
                return warm, True
            self._schedule_codex_close(warm)
        return await self._start_codex(key), False

    def _release_codex(self, slot: _CodexSlot, warm: _WarmCodex) -> None:
        warm.used_at = self._clock().timestamp()
        if self._closed:
            self._schedule_codex_close(warm)
            return
        slot.idle.append(warm)
        while len(slot.idle) > _MAX_CODEX_IDLE_PER_SCOPE:
            self._schedule_codex_close(slot.idle.pop(0))

    def _schedule_codex_close(self, warm: _WarmCodex) -> None:
        self._one_offs.spawn("side_worker", _close_codex_parts_now(warm.server, warm.folder))

    async def _start_codex(self, key: CodexSlotKey) -> _WarmCodex:
        now = self._clock().timestamp()
        folder = codex_subscription.work_folder()
        work = Path(folder.name) / "work"
        work.mkdir(exist_ok=True)
        models = codex_program.write_models(
            Path(folder.name), key.model, key.effort, sign_in=key.sign_in
        )
        argv = codex_program.arguments(
            key.codex, models, key.model, key.effort, sign_in=key.sign_in
        )
        server: AppServer | None = None
        try:
            server = await codex_app_server.start(
                argv, codex_program.environment(key.sign_in), work
            )
            connection = Connection(server)
            hello = await connection.request(
                "initialize",
                {
                    "clientInfo": {"name": "atlas", "title": "Atlas", "version": "1"},
                    "capabilities": {"experimentalApi": True},
                },
            )
            await connection.notify("initialized")
            found = await connection.request("account/read", {})
            account, plan, email = codex_program.parse_account(found.get("account"))
            version = codex_program.parse_version(hello.get("userAgent"))
            opened = codex_program.Opened(connection, work, account, plan, email, version)
            if (words := refused_words(opened.account, key.sign_in)) is not None:
                raise YourKeyNeeded(words, cause=f"Codex is signed in as {opened.account}")
            disabled = codex_program.disabled_extensions(
                await connection.request("config/read", {})
            )
        except BaseException:
            await _close_codex_parts_now(server, folder)
            raise

        warm = _WarmCodex(key, server, opened, disabled, folder, now)
        if self._closed:
            await _close_codex_parts_now(server, folder)
            raise CodexBroke("side worker pool closed")
        return warm

    def warm_for(self, database: sqlite3.Connection) -> None:
        """Proactively warm the active subscription's side worker on engine start."""
        if self._closed or model_keys.has_working_background(database):
            return
        if claude_subscription.chosen(database):
            if importlib.util.find_spec("claude_agent_sdk") is None:
                return
            sign_in = claude_subscription.signed_in_with(database)
            claude = claude_subscription.users_claude()
            if claude is None or subscription_choice.atlas_folder_gone("claude", sign_in):
                return
            from atlas.harness import claude_once
            from atlas.harness.titles import TITLE_PROMPT

            effort = config.language_model().effort.title
            key = claude_slot_key(
                claude,
                sign_in,
                model=CLAUDE_FAST_MODEL,
                effort=effort,
                prompt=(TITLE_PROMPT, None),
            )
            self.schedule_claude_warm(
                key,
                instructions=TITLE_PROMPT,
                options_factory=lambda path: claude_once.build_options(
                    path,
                    None,
                    claude,
                    sign_in,
                    effort=effort,
                    chosen_model=CLAUDE_FAST_MODEL,
                ),
            )
            return

        if codex_subscription.chosen(database):
            sign_in = codex_subscription.signed_in_with(database)
            codex = codex_subscription.users_codex()
            if codex is None or subscription_choice.atlas_folder_gone("chatgpt", sign_in):
                return
            chosen_sub = model_keys.subscription(database)
            chosen_model = chosen_sub.model if chosen_sub and chosen_sub.name == "chatgpt" else None
            warm_scopes: tuple[tuple[str, Effort], ...] = (
                ("title", config.language_model().effort.title),
                ("auto_review", config.reviewer_model().effort),
            )
            for scope, effort in warm_scopes:
                key = CodexSlotKey(
                    codex=codex,
                    sign_in=sign_in,
                    model=chosen_model,
                    effort=effort,
                    scope=scope,
                )
                self._one_offs.spawn("side_worker", self._warm_codex(key))

    async def _warm_codex(self, key: CodexSlotKey) -> None:
        slot = self._codex_slot(key.scope)
        try:
            if self._closed or slot.idle:
                return
            warm = await self._start_codex(key)
            self._release_codex(slot, warm)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug("background Codex side-worker warmup failed", exc_info=True)

    async def aclose(self) -> None:
        """Disconnect every idle warm worker and clean up temp folders."""
        self._closed = True
        idle = list(self._claude_idle.values())
        self._claude_idle.clear()
        for slot in idle:
            await _close_claude_now(slot.client, slot.folder)
        for codex_slot in list(self._codex_slots.values()):
            while codex_slot.idle:
                warm = codex_slot.idle.pop()
                await _close_codex_parts_now(warm.server, warm.folder)


async def _close_codex_parts_now(
    server: AppServer | None, folder: tempfile.TemporaryDirectory[str]
) -> None:
    try:
        if server is not None:
            with suppress(OSError):
                await server.close()
    finally:
        with suppress(OSError):
            folder.cleanup()


async def _await_warming(warming: asyncio.Future[_WarmClaude | None]) -> None:
    with suppress(Exception):
        try:
            await asyncio.shield(warming)
        except asyncio.CancelledError:
            task = asyncio.current_task()
            if not warming.cancelled() or (task is not None and task.cancelling()):
                raise


async def _close_claude_now(client: ClaudeClient, folder: tempfile.TemporaryDirectory[str]) -> None:
    try:
        with suppress(Exception):
            await client.__aexit__(None, None, None)
    finally:
        with suppress(OSError):
            folder.cleanup()
