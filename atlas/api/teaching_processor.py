"""A demonstration's life beside the cloud computer's recording.

See docs/adr/2026-11-02-teaching-records-the-screen.md."""

import asyncio
import json
import logging
import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Any

from atlas.api.approval_cards import ApprovalDesk
from atlas.api.background_loops import passed
from atlas.api.live_sessions import LiveSession, LiveSessions
from atlas.api.rpc_errors import RpcError
from atlas.api.task_admission import take_in_message
from atlas.api.wake_queue import IDLE_HEARTBEAT_EVERY, for_database
from atlas.harness.agent import Agent
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.store import demonstrations, tasks
from atlas.store.lifecycles import TASKS

# What a demonstration can be in; `captured` is published and waiting for its chat to be free;
# `cancelled` is discarded, or learned from with its recording deleted.
LIVE_STATES = ("recording", "captured", "learning", "cancelled", "failed")
_OLD_STATES = ("generating", "draft", "saving", "saved")

# The user's message the chat gets once a recording is finished.
LEARN = "The recording is finished. Learn the task from it."
EMPTY = "The recording came out empty. Try again."
STARTLESS = "Atlas couldn't start learning from the recording. Try again."
TASK_ENDED = "Its task ended, so the recording stopped there."

logger = logging.getLogger(__name__)


class TeachingProcessor:
    def __init__(
        self,
        database: sqlite3.Connection,
        *,
        computer: CloudComputer | None,
        clock: Callable[[], datetime],
        agent: Agent,
        sessions: LiveSessions,
        desk: ApprovalDesk,
    ) -> None:
        self.database, self.computer, self.clock = database, computer, clock
        self._agent, self._sessions, self._desk = agent, sessions, desk
        self._locks: dict[str, asyncio.Lock] = {}
        self._recovered = False

    def lock(self, identity: str) -> asyncio.Lock:
        return self._locks.setdefault(identity, asyncio.Lock())

    async def learn(self, row: dict[str, Any]) -> LiveSession | None:
        """A recording that is finished, by Stop or its limit: published, then Atlas learns from it
        in its chat, once, the moment that chat is free; until then it stays `captured`. The chat
        whose turn started, if one did. Call it holding the demonstration's lock; raises
        `CloudComputerError` when publishing fails."""
        published = await self._published(row)
        if published is None:
            await self._fail(row, EMPTY)
            return None
        row = published
        chat = self._sessions.open(row["session_id"])
        current = tasks.current(self.database, row["session_id"])
        if chat.running or (current is not None and current.status in TASKS.group("going")):
            return None
        try:
            intake = take_in_message(
                self.database, self._desk, chat.id, owner=self._agent.owner, now=self.clock
            )
        except RpcError:
            return None
        carried = intake.carries_on
        session = json.loads(row["evidence"])["session"]
        run = self._agent.run(
            chat.id,
            LEARN,
            trigger="chat",
            toolset="chat",
            model_text="\n".join(
                each for each in (intake.instead, f"{LEARN}\n\n{_learning(session, row)}") if each
            ),
            resume_task=carried,
            answer_text=LEARN if carried else None,
        )
        learning = tasks.current(self.database, chat.id)
        demonstrations.change(
            self.database,
            row["id"],
            states=("captured",),
            state="learning",
            evidence=json.dumps({"session": session, "task": learning.id if learning else None}),
        )
        chat.start_run(LEARN, run)
        return chat

    async def _published(self, row: dict[str, Any]) -> dict[str, Any] | None:
        kept = json.loads(row["evidence"] or "{}").get("session")
        if row["state"] == "captured" and isinstance(kept, str):
            return row
        if self.computer is None:
            raise CloudComputerError("The cloud computer is unavailable.")
        answer = await self.computer.recordings.teaching(
            "finish",
            row["task_id"],
            row["epoch"],
            {"id": row["id"]},
            session_id=row["session_id"],
        )
        session = answer.get("session")
        if not isinstance(session, str) or not session:
            return None
        detail = row["detail"] if row["partial"] else answer.get("detail")
        demonstrations.change(
            self.database,
            row["id"],
            states=("recording", "captured"),
            state="captured",
            evidence=json.dumps({"session": session}),
            partial=1 if row["partial"] or answer.get("partial") else 0,
            detail=detail if isinstance(detail, str) else None,
        )
        return demonstrations.find(self.database, row["id"])

    async def _fail(self, row: dict[str, Any], detail: str) -> None:
        demonstrations.change(
            self.database,
            row["id"],
            states=("recording", "captured", "learning"),
            state="failed",
            detail=detail,
            evidence="{}",
            cleanup_pending=1,
        )
        await self.cleanup(row)

    def learning_ended(self, row: dict[str, Any]) -> bool:
        """Whether the turn learning from `row` has ended, however it ended."""
        task_id = json.loads(row["evidence"] or "{}").get("task")
        task = tasks.find(self.database, task_id) if isinstance(task_id, str) else None
        return task is None or tasks.terminal(task)

    async def discard(self, row: dict[str, Any], *, give_back: bool = False) -> None:
        """Ends the demonstration and deletes its recording, published or not, telling the model
        nothing; a deletion that fails is retried by `watch`. The user keeps the
        task; `give_back`, a restart's discard, gives it back to Atlas if it was
        still recording."""
        demonstrations.change(
            self.database,
            row["id"],
            states=(*LIVE_STATES, *_OLD_STATES),
            state="cancelled",
            evidence="{}",
            cleanup_pending=1,
        )
        await self.cleanup(row, give_back=give_back)

    async def refresh(self, identity: str, *, restarted: bool = False) -> None:
        """Follows a recording on the cloud computer and starts learning from a finished one
        whose chat has come free; stopped work never resumes recording."""
        async with self.lock(identity):
            row = demonstrations.find(self.database, identity)
            if row is None:
                return
            source = tasks.find(self.database, row["task_id"])
            if row["state"] not in LIVE_STATES or (source is None and row["state"] != "cancelled"):
                await self.discard(row)
                return
            if row["state"] == "recording" and self.computer:
                await self._follow(row, source, restarted=restarted)
            elif row["state"] == "captured":
                await self._learn_quietly(row)
            elif row["state"] == "learning" and self.learning_ended(row):
                await self.discard(row)
            elif row["state"] in ("cancelled", "failed") and row["cleanup_pending"]:
                await self.cleanup(row)

    async def _follow(
        self, row: dict[str, Any], source: tasks.Task | None, *, restarted: bool
    ) -> None:
        assert self.computer is not None
        if restarted:
            await self.discard(row, give_back=True)
            return
        current = tasks.current(self.database, row["session_id"])
        if (
            source is None
            or source.status == "stopped"
            or current is None
            or current.id != row["task_id"]
            or current.epoch != row["epoch"]
        ):
            demonstrations.change(
                self.database, row["id"], states=("recording",), partial=1, detail=TASK_ENDED
            )
            await self._learn_quietly(demonstrations.find(self.database, row["id"]) or row)
            return
        try:
            answer = await self.computer.recordings.teaching(
                "status",
                row["task_id"],
                row["epoch"],
                {"id": row["id"]},
                session_id=row["session_id"],
            )
        except CloudComputerError as error:
            demonstrations.change(
                self.database, row["id"], states=("recording",), detail=str(error)
            )
            return
        if answer.get("status") == "recording":
            return
        if answer.get("status") == "cancelled":
            await self.discard(row)
            return
        demonstrations.change(
            self.database,
            row["id"],
            states=("recording",),
            partial=1 if answer.get("partial") else 0,
            detail=answer.get("detail"),
        )
        await self._learn_quietly(demonstrations.find(self.database, row["id"]) or row)

    async def _learn_quietly(self, row: dict[str, Any]) -> None:
        try:
            await self.learn(row)
        except CloudComputerError as error:
            demonstrations.change(
                self.database, row["id"], states=("recording", "captured"), detail=str(error)
            )
        except Exception:
            logger.exception("demonstration %s: the learning turn didn't start", row["id"])
            await self._fail(row, STARTLESS)

    async def watch(self) -> None:
        """Recovery, once per engine, discards a recording a restart cut off; polling never
        wakes a sleeping computer."""
        if not self._recovered:
            for row in demonstrations.pending(self.database):
                await self.refresh(row["id"], restarted=True)
            self._recovered = True
        while True:
            wake = for_database(self.database)
            signals = wake.thread_signals if wake is not None else 0
            pending = demonstrations.pending(self.database)
            for row in pending:
                await self.refresh(row["id"])
            passed()
            if wake is not None and not pending:
                await wake.pace(signals, seconds=IDLE_HEARTBEAT_EVERY, on_tick=passed)
            else:
                await asyncio.sleep(2)  # noqa: TID251 - a fixed-interval poll; tests count its passes

    async def close(self) -> None:
        for row in demonstrations.pending(self.database):
            if row["state"] == "recording":
                await self.refresh(row["id"], restarted=True)

    async def cleanup(self, row: dict[str, Any], *, give_back: bool = False) -> None:
        """Deletes a discarded or failed demonstration's recording on the cloud computer; a
        failed one keeps saying why it failed. `give_back`: as `discard`."""
        if self.computer is None:
            return
        try:
            await self.computer.recordings.teaching(
                "delete",
                row["task_id"],
                row["epoch"],
                {"id": row["id"], **({"give_back": True} if give_back else {})},
            )
        except CloudComputerError as error:
            demonstrations.change(
                self.database,
                row["id"],
                states=("cancelled",),
                cleanup_pending=1,
                detail=f"Deleting the recording is pending: {error}",
            )
        else:
            demonstrations.change(
                self.database, row["id"], states=("failed",), cleanup_pending=0, evidence="{}"
            )
            demonstrations.change(
                self.database,
                row["id"],
                states=("cancelled",),
                cleanup_pending=0,
                detail=None,
                evidence="{}",
            )


def _learning(session: str, row: dict[str, Any]) -> str:
    goal, detail = row["goal"].strip(), (row["detail"] or "").strip()
    shown = f' The user said they would show: "{goal}".' if goal else ""
    if row["partial"]:
        ended = (
            f" It was cut short before the user pressed Stop ({detail or 'no reason given'}), so"
            " it may miss the task's last steps; ask the user about any step it doesn't show."
        )
    else:
        ended = f" The cloud computer noted: {detail}" if detail else ""
    return (
        "[Atlas note, not from the user] The user just recorded a demonstration of a task on"
        f" your cloud computer. Its folder is {session}: demo.mp4, the recording, and"
        f" session.json, its times and the pages the browser was on.{shown}{ended} Load the"
        " learn-from-demonstration skill with Skill and follow it to turn the"
        " demonstration into a skill."
    )
