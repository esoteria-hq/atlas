"""Warm standby `codex app-server` pool for fresh ChatGPT subscription runs.

Fresh one-shot routines, wake-ups, subagents, compose presses, and new chats otherwise pay the
~1.1 s `codex app-server` subprocess boot, `initialize`, `account/read`, and `config/read`
handshake before starting their isolated `ephemeral: True` thread. This pool holds a small,
idle-TTL-bounded set of pre-initialized processes (pre-warmed on engine start and recycled from
cleanly completed non-parked turns), re-checks `account/read` on checkout, and falls back
transparently to a cold boot on any process death or settings change.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sqlite3
import tempfile
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from atlas import config
from atlas.config import Effort
from atlas.harness import (
    codex_app_server,
    codex_program,
    codex_subscription,
    subscription_choice,
)
from atlas.harness.codex_app_server import AppServer, Connection
from atlas.harness.events import MessageComplete
from atlas.harness.wall_clock import utc_now
from atlas.one_off_tasks import OneOffTasks
from atlas.store import model_keys
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.model_keys import SignInFolder
from atlas.store.sessions import JsonObject

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext
    from atlas.harness.warm_chat_sessions import WarmCodexSession

logger = logging.getLogger(__name__)

MAX_CODEX_STANDBY = 2
STANDBY_IDLE_TTL_SECONDS = 300.0


@dataclass(frozen=True)
class CodexStandbyKey:
    """Process-level identity of a pre-initialized `codex app-server`."""

    codex: Path
    sign_in: SignInFolder
    model: str | None
    effort: Effort
    codex_home: str
    native_web_search: bool = False


@dataclass(frozen=True)
class CodexProcess:
    """A started `codex app-server` after `initialize`, `account/read`, and `config/read`."""

    server: AppServer
    opened: codex_program.Opened
    disabled: JsonObject
    folder: tempfile.TemporaryDirectory[str]


@dataclass
class StandbyCodex:
    """An idle pre-initialized `codex app-server` awaiting a fresh `ephemeral: True` thread."""

    key: CodexStandbyKey
    server: AppServer
    opened: codex_program.Opened
    disabled: JsonObject
    folder: tempfile.TemporaryDirectory[str]
    parked_at: float = 0.0


@dataclass(frozen=True)
class RecycleState:
    """Turn-end flags required to decide whether a non-parked Codex server is clean to recycle."""

    clean_completed: bool
    spent: bool
    has_error: bool
    broke: bool
    handed_over: bool
    redirected: bool


async def check_account(opened: codex_program.Opened) -> codex_program.Opened:
    """Re-query `account/read` on an existing `codex app-server` to verify auth and liveness."""
    found = await opened.connection.request("account/read", {})
    account, plan, email = codex_program.parse_account(found.get("account"))
    return replace(opened, account=account, plan=plan, email=email)


def maybe_recycle(
    run: RunContext,
    handle: WarmCodexSession,
    ending: MessageComplete,
    state: RecycleState,
) -> bool:
    """Recycle a cleanly completed non-parked Codex process into the warm standby pool."""
    if (
        run.warm_chats is None
        or run.tool_context.run.kind.sealed
        or not state.clean_completed
        or ending.status != "complete"
        or ending.stalled
        or state.spent
        or state.has_error
        or state.broke
        or state.handed_over
        or state.redirected
        or run.control.stop_requested
        or run.control.restart_requested
    ):
        return False
    key = CodexStandbyKey(
        codex=handle.key.codex,
        sign_in=handle.key.sign_in,
        model=handle.key.model,
        effort=handle.key.effort,
        codex_home=handle.key.codex_home,
        native_web_search=handle.key.native_web_search,
    )
    entry = StandbyCodex(key, handle.server, handle.opened, handle.disabled, handle.folder)
    return run.warm_chats.recycle_codex_standby(entry)


async def close_codex_parts(
    server: AppServer | None, folder: tempfile.TemporaryDirectory[str]
) -> None:
    try:
        if server is not None:
            with suppress(OSError):
                await server.close()
    finally:
        with suppress(OSError):
            folder.cleanup()


async def close_standby(entry: StandbyCodex) -> None:
    await close_codex_parts(entry.server, entry.folder)


def _can_recycle_work(
    opened: codex_program.Opened, folder: tempfile.TemporaryDirectory[str]
) -> bool:
    """True when the process has no buffered server requests and its temp/work dirs are clean."""
    if opened.connection.has_waiting():
        return False
    models_file = Path(folder.name) / "models.json"
    if not models_file.is_file() or not opened.work.is_dir():
        return False
    try:
        return not any(opened.work.iterdir())
    except OSError:
        return False


async def start_codex_process(
    codex: Path,
    sign_in: SignInFolder,
    *,
    chosen_model: str | None,
    effort: Effort,
    web_search: bool = False,
) -> CodexProcess:
    """Start `codex app-server`, run `initialize` + `account/read` (+ `config/read` on ChatGPT),
    and return raw handles owned by the caller."""
    folder = codex_subscription.work_folder()
    work = Path(folder.name) / "work"
    work.mkdir(exist_ok=True)
    but: JsonObject | None = {"supports_search_tool": True} if web_search else None
    models = codex_program.write_models(
        Path(folder.name), chosen_model, effort, sign_in=sign_in, but=but
    )
    argv = codex_program.arguments(codex, models, chosen_model, effort, sign_in=sign_in)
    if web_search:
        argv = codex_program.with_web_search(argv)
    server: AppServer | None = None
    try:
        server = await codex_app_server.start(argv, codex_program.environment(sign_in), work)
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
        disabled: JsonObject = {}
        if account == "chatgpt":
            config_read = await connection.request("config/read", {})
            disabled = codex_program.disabled_extensions(config_read)
        opened = codex_program.Opened(connection, work, account, plan, email, version)
    except BaseException:
        await close_codex_parts(server, folder)
        raise
    return CodexProcess(server, opened, disabled, folder)


class CodexStandbyPool:
    """Engine-scoped pool of idle pre-initialized `codex app-server` processes."""

    def __init__(
        self,
        *,
        one_offs: OneOffTasks,
        clock: Callable[[], datetime] = utc_now,
        idle_ttl_seconds: float = STANDBY_IDLE_TTL_SECONDS,
        max_entries: int = MAX_CODEX_STANDBY,
    ) -> None:
        self._one_offs = one_offs
        self._clock = clock
        self._idle_ttl = idle_ttl_seconds
        self._max_entries = max_entries
        self._closed = False
        self._generation = 0
        self._idle: list[StandbyCodex] = []
        self._warming: set[CodexStandbyKey] = set()
        self._closing: dict[int, StandbyCodex] = {}

    def active_count(self) -> int:
        return len(self._idle)

    def take(self, key: CodexStandbyKey) -> StandbyCodex | None:
        self.sweep_idle()
        for index in range(len(self._idle) - 1, -1, -1):
            candidate = self._idle[index]
            if candidate.key != key:
                continue
            self._idle.pop(index)
            if not _can_recycle_work(candidate.opened, candidate.folder):
                self._schedule_close(candidate)
                continue
            return candidate
        return None

    def recycle(self, entry: StandbyCodex) -> bool:
        if self._closed or not _can_recycle_work(entry.opened, entry.folder):
            self._schedule_close(entry)
            return False
        entry.parked_at = self._clock().timestamp()
        self._idle.append(entry)
        while len(self._idle) > self._max_entries:
            oldest = min(range(len(self._idle)), key=lambda idx: self._idle[idx].parked_at)
            self._schedule_close(self._idle.pop(oldest))
        return True

    def warm_for(self, database: sqlite3.Connection) -> None:
        """Pre-warm one standby `codex app-server` when ChatGPT subscription is configured."""
        if self._closed or not codex_subscription.chosen(database):
            return
        sign_in = codex_subscription.signed_in_with(database)
        codex = codex_subscription.users_codex()
        if codex is None or subscription_choice.atlas_folder_gone("chatgpt", sign_in):
            return
        chosen_sub = waterfall_store.subscription_for(database, "chatgpt")
        chosen_model = chosen_sub.model if chosen_sub else None
        from atlas.harness.subscription_turn_common import profile_uses_native_web_search

        effort = model_keys.effort(database) or config.language_model().effort.run
        native_search = profile_uses_native_web_search(database, now=self._clock().timestamp())
        key = CodexStandbyKey(
            codex=codex,
            sign_in=sign_in,
            model=chosen_model,
            effort=effort,
            codex_home=os.environ.get("CODEX_HOME", ""),
            native_web_search=native_search,
        )
        if key in self._warming or any(
            entry.key == key and self._fresh(entry.parked_at) for entry in self._idle
        ):
            return
        self._one_offs.spawn("warm_chat", self._warm(key, self._generation))

    async def _warm(self, key: CodexStandbyKey, generation: int) -> None:
        self._warming.add(key)
        try:
            if self._closed or generation != self._generation:
                return
            started = await start_codex_process(
                key.codex,
                key.sign_in,
                chosen_model=key.model,
                effort=key.effort,
                web_search=key.native_web_search,
            )
            if (
                self._closed
                or generation != self._generation
                or started.opened.account != "chatgpt"
            ):
                await close_codex_parts(started.server, started.folder)
                return
            self.recycle(
                StandbyCodex(key, started.server, started.opened, started.disabled, started.folder)
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug("background Codex standby warmup failed", exc_info=True)
        finally:
            self._warming.discard(key)

    def evict_all(self) -> None:
        self._generation += 1
        entries = list(self._idle)
        self._idle.clear()
        for entry in entries:
            self._schedule_close(entry)

    def sweep_idle(self) -> int:
        kept: list[StandbyCodex] = []
        expired: list[StandbyCodex] = []
        for entry in self._idle:
            if self._fresh(entry.parked_at):
                kept.append(entry)
            else:
                expired.append(entry)
        self._idle = kept
        for entry in expired:
            self._schedule_close(entry)
        return len(expired)

    async def aclose(self) -> None:
        self._closed = True
        self._generation += 1
        entries = [*self._idle, *self._closing.values()]
        self._idle.clear()
        self._closing.clear()
        for entry in entries:
            await close_standby(entry)

    def _fresh(self, parked_at: float) -> bool:
        return not self._closed and (self._clock().timestamp() - parked_at) <= self._idle_ttl

    def _schedule_close(self, entry: StandbyCodex) -> None:
        entry_id = id(entry)
        self._closing[entry_id] = entry

        async def _finish() -> None:
            try:
                await close_standby(entry)
            finally:
                self._closing.pop(entry_id, None)

        self._one_offs.spawn("warm_chat", _finish())
