"""A Rolodex reading's check: its held copy is checked claim by claim before it lands.

See docs/adr/2026-11-25-a-rolodex-readings-changes-are-checked-before-they-land.md."""

import asyncio
import contextlib
import logging
import sqlite3
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Literal

from atlas import config
from atlas.harness.agent import Agent
from atlas.harness.loop import RUN_ANSWER_TOKENS
from atlas.harness.openai_transport import least_reserved
from atlas.store import rolodex_held, rolodex_log, rolodex_readings, task_states, tasks
from atlas.store.allowances import set_spend_cap
from atlas.store.db import transaction
from atlas.store.rolodex_held import Applied, FileChange
from atlas.store.rolodex_pages import Refused
from atlas.store.rolodex_readings import CHECK_TOOLSET, DAILY, LOGGED, Held
from atlas.store.rolodex_top_block import is_page_path

logger = logging.getLogger(__name__)

_HEADING = "Rolodex check"
_SHOWN = 30_000

# What comes next for a held copy: its reading still at work (or waiting on its card) holds up
# nothing; one with no reading behind it, or that can't be read, is dropped; an ended reading's is
# checked, then applied once its check ended.
type Step = Literal["reading", "drop", "check", "checking", "apply"]


def _step(row: Held | None, broken: Callable[[], bool]) -> Step:
    if row is not None and not row.ended:
        return "reading"
    if row is not None and row.check is not None and not row.checked:
        return "checking"
    if row is None or broken():
        return "drop"
    return "check" if row.check is None else "apply"


class RolodexChecks:
    """The checks' step of the readings' tick (`api.rolodex_reading`)."""

    def __init__(self, agent: Agent, database: sqlite3.Connection) -> None:
        self._agent, self._database = agent, database
        self._applying: asyncio.Task[tuple[str, Applied | None]] | None = None
        self._landing: str | None = None
        self._last_copies: list[str] | None = None
        self.clashed: dict[str, set[str]] = {}

    def tick(self, local: datetime) -> bool:
        """Move each held copy of a reading that ended on a step; whether any is still held for
        one, so the next reading waits until its changes are in the Rolodex."""
        if self._applying is not None:
            if not self._applying.done():
                self._last_copies = None
                return True
            if not self._applying.cancelled() and self._applying.exception() is None:
                task, applied = self._applying.result()
                if applied is not None and (applied.kept_real or applied.refused):
                    self.clashed[task] = set(applied.kept_real) | set(applied.refused)
            self._applying, self._landing = None, None
        copies = rolodex_held.readings()
        self._last_copies = list(copies)
        if not copies:
            return False
        rows = rolodex_readings.held(self._database, copies)
        waiting = False
        for task in copies:
            row = rows.get(task)
            step = _step(row, lambda task=task: rolodex_held.broken(task))
            if step == "reading":
                continue
            if step == "drop" or row is None:
                logger.warning("dropped the Rolodex's held copy of %s, which can't be read", task)
                rolodex_held.drop(task)
                if task in self._last_copies:
                    self._last_copies.remove(task)
                continue
            waiting = True
            if step == "check":
                self._check(task, row, local)
            elif step == "apply":
                stopped = row.check_status not in (None, "completed")
                self._apply(task, row, local, _STOPPED if stopped else None)
            if self._applying is not None:
                return True
        return waiting

    def _check(self, task: str, row: Held, local: datetime) -> None:
        changed = [each for each in rolodex_held.changes(task) if is_page_path(each.path)]
        if not changed:
            self._apply(task, row, local, None)
            return
        left = _left(self._database, row)
        least = least_reserved(config.language_model().model, RUN_ANSWER_TOKENS)
        if left is not None and left <= least:
            limit = "first fill's" if row.kind == "first_fill" else "day's"
            self._apply(task, row, local, f"not checked: the {limit} spending limit is spent")
            return
        name = _name(row, local)
        with transaction(self._database):
            if tasks.queued_count(self._database) >= config.execution_policy().queued_tasks:
                return
            check = self._agent.admit(
                uuid.uuid4().hex,
                _HEADING,
                trigger="job",
                toolset=CHECK_TOOLSET,
                model_text=_words(name, changed),
                surface="rolodex",
            )
            if left is not None:
                set_spend_cap(self._database, check.id, left)
            rolodex_readings.record_check(self._database, row.id, check.id)
            task_states.release_to_ready(self._database, check.id)

    def _apply(self, task: str, row: Held, local: datetime, said: str | None) -> None:
        at = local.strftime("%Y-%m-%d %H:%M")
        heading = f"{_name(row, local)}: {said}" if said else None
        self._landing = task
        self._applying = self._agent.one_offs.spawn(
            "rolodex_apply", asyncio.to_thread(_land, task, heading, at)
        )

    def held(self) -> set[str]:
        """The readings whose changes aren't all in the Rolodex as far as the tick knows: each
        with a held copy, and the one landing until what applying did (its `clashed`) is
        recorded, though applying drops its copy before it returns."""
        landing = {self._landing} if self._landing is not None else set[str]()
        copies = self._last_copies if self._last_copies is not None else rolodex_held.readings()
        return set(copies) | landing

    def settled(self) -> None:
        """The batches of the readings applied so far are settled: forget their clashes."""
        self.clashed.clear()


_STOPPED = "stopped before it finished; what it didn't check landed as the reading wrote it"


def _land(task: str, heading: str | None, at: str) -> tuple[str, Applied | None]:
    try:
        if heading is not None:
            with rolodex_held.held(task), contextlib.suppress(Refused):
                rolodex_log.add("check", heading, at=at)
        applied = rolodex_held.apply(task)
    except Exception:
        logger.exception("the Rolodex's held copy of %s couldn't be applied; dropped", task)
        rolodex_held.drop(task)
        return task, None
    if applied.kept_real or applied.refused:
        logger.info(
            "applied the Rolodex's held copy of %s: kept the Rolodex's %s, refused %s",
            task,
            applied.kept_real,
            applied.refused,
        )
    return task, applied


def _left(database: sqlite3.Connection, row: Held) -> float | None:
    settings = config.rolodex_settings()
    if row.kind == "glances":
        return None
    if row.kind == "first_fill":
        spent = rolodex_readings.spent(database, "first_fill")
        return rolodex_readings.left_of(settings.first_fill_usd, spent)
    spent = rolodex_readings.spent(database, *DAILY, day=row.day)
    return rolodex_readings.left_of(settings.daily_usd, spent)


def _name(row: Held, local: datetime) -> str:
    began = datetime.fromtimestamp(row.started_at, local.tzinfo)
    return f"{LOGGED[row.kind]} of {began.strftime('%Y-%m-%d %H:%M')}"


def _words(name: str, changed: list[FileChange]) -> str:
    shown: list[str] = []
    listed: list[str] = []
    used = 0
    for each in changed:
        diff = _hunks(each.diff)
        if used + len(diff) > _SHOWN:
            listed.append(f"- {each.path} ({each.how})")
            continue
        used += len(diff)
        shown.append(f"### {each.path} ({each.how})\n```diff\n{diff}\n```")
    words = (
        f"A check of the Rolodex's {name}, before its changes reach the pages the user reads."
        f" Name it `{name}` in your log heading. The pages it made or changed, each as what it"
        " took out (`-`) and added (`+`):\n\n" + "\n\n".join(shown)
    )
    if listed:
        words += (
            "\n\nThese pages changed too, past what this message shows: read each whole with"
            " ReadRolodexFile and check what it says now.\n" + "\n".join(listed)
        )
    return words


def _hunks(diff: str) -> str:
    start = diff.find("\n@@")
    return (diff[start + 1 :] if start >= 0 else diff).rstrip("\n")
