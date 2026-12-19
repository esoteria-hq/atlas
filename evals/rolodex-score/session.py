"""Resilient WebSocket session, turn settling, and first-fill status helpers for rolodex-score."""

import contextlib
import json
import time
from contextlib import closing
from dataclasses import dataclass
from typing import Any

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.api.rpc import Rpc

type Json = dict[str, Any]

MAX_RECONNECT_ATTEMPTS = 10
POLL_EVERY = 0.1
TURN_TIMEOUT = 300.0
# Matches atlas.api.rolodex_reading_due wait intervals between first-fill batches.
BETWEEN_FILLS_SECONDS = 60.0
AFTER_A_FAILURE_SECONDS = 3600.0
AFTER_NO_PROGRESS_SECONDS = 86400.0
_ACTIVE_WAIT_REASONS = frozenset(
    {"children", "command", "background-command", "coding-job", "capacity", "provider"}
)


class RpcSession:
    """One `/ws` client that reconnects and replays missed session events after a disconnect."""

    def __init__(self, desktop: TestClient) -> None:
        self._desktop = desktop
        self._stack = contextlib.ExitStack()
        self.rpc = self._open()

    def _open(self) -> Rpc:
        return Rpc(self._stack.enter_context(self._desktop.websocket_connect("/ws")))

    def __enter__(self) -> "RpcSession":
        return self

    def __exit__(self, *_: object) -> None:
        self._stack.close()

    def _reset(self) -> None:
        self._stack.close()
        self._stack = contextlib.ExitStack()
        self.rpc = self._open()

    def call(self, method: str, params: Json | None = None) -> Json:
        try:
            return self.rpc.call(method, params)
        except WebSocketDisconnect:
            self._reset()
            return self.rpc.call(method, params)

    def reconnect(self, session: str, epoch: str, last_seen: int) -> tuple[list[Json], bool, int]:
        self._reset()
        caught_up = self.rpc.call(
            "session.events.since",
            {"session_id": session, "epoch": epoch, "last_seen": last_seen},
        )
        events = list(caught_up.get("events") or [])
        truncated = bool(caught_up.get("truncated"))
        latest_seq = int(caught_up.get("latest_seq") or last_seen)
        return events, truncated, latest_seq


@dataclass(frozen=True)
class FillStatus:
    done: bool
    busy: bool
    envelopes_done: bool
    envelope_problem: bool
    next_fill_at: float | None
    stalled: bool
    retry_wait: bool = False
    failed_reading: bool = False
    reading_id: str | None = None


def fill_status(now: float) -> FillStatus:
    from atlas import config
    from atlas.api import rolodex_batches as batches
    from atlas.api.rolodex_reading import first_fill, owed_fills
    from atlas.harness.loop import RUN_ANSWER_TOKENS
    from atlas.harness.openai_transport import least_reserved
    from atlas.store import rolodex_envelopes, rolodex_held, rolodex_readings
    from atlas.store import rolodex_to_read as to_read
    from atlas.store.db import connect

    with closing(connect()) as database:
        sources = batches.envelope_sources(database)
        reads = rolodex_envelopes.reads(database)
        envelope_problem = any(read.problem is not None for read in reads)
        envelopes_done = bool(sources) and all(
            batches.still_read(database, conn).read_back for conn in sources
        )
        owed = owed_fills(database, None)
        done = first_fill(database, None).done or (envelopes_done and not owed)
        busy = (
            rolodex_readings.at_work(database)
            or bool(rolodex_held.readings())
            or to_read.being_read(database) > 0
        )
        if done or busy or not envelopes_done or envelope_problem:
            return FillStatus(done, busy, envelopes_done, envelope_problem, None, False)
        last = database.execute(
            "SELECT r.id, r.started_at, t.status, r.owed, r.mac_on_line FROM rolodex_readings r"
            " LEFT JOIN tasks t ON t.id = r.task_id WHERE r.kind = 'first_fill'"
            " ORDER BY r.started_at DESC LIMIT 1"
        ).fetchone()
        if last is None:
            return FillStatus(False, False, True, False, now + 1.0, False)
        reading_id, started, status, owed_then, mac_then = last
        settings = config.rolodex_settings()
        least = least_reserved(config.language_model().model, RUN_ANSWER_TOKENS)
        spent = rolodex_readings.spent(database, "first_fill")
        fill_left = rolodex_readings.left_of(settings.first_fill_usd, spent)
        can_pay = rolodex_readings.pays(database, fill_left, least, "first_fill")
        if not can_pay:
            return FillStatus(False, False, True, False, None, True, reading_id=str(reading_id))
        owed_now = json.dumps(
            [
                *(
                    [
                        each.source,
                        each.connected_at,
                        each.reached_back_to and each.reached_back_to.isoformat(),
                    ]
                    for each in owed
                ),
                to_read.waiting(database),
            ]
        )
        no_progress = owed_then == owed_now and not bool(mac_then)
        if status == "failed":
            return FillStatus(
                False,
                False,
                True,
                False,
                float(started) + AFTER_A_FAILURE_SECONDS + 1.0,
                False,
                retry_wait=True,
                failed_reading=True,
                reading_id=str(reading_id),
            )
        if no_progress:
            return FillStatus(
                False,
                False,
                True,
                False,
                float(started) + AFTER_NO_PROGRESS_SECONDS + 1.0,
                False,
                retry_wait=True,
                reading_id=str(reading_id),
            )
        return FillStatus(
            False,
            False,
            True,
            False,
            float(started) + BETWEEN_FILLS_SECONDS + 1.0,
            False,
            reading_id=str(reading_id),
        )


def _collect_events(
    batch: list[Json],
    collected: list[Json],
    *,
    session: str,
    last_seen: int,
) -> int:
    for event in batch:
        if event.get("session_id") != session:
            continue
        seq = event.get("seq")
        if isinstance(seq, int):
            if seq <= last_seen:
                continue
            last_seen = seq
        collected.append(event)
    return last_seen


def recover_sent_messages(client: RpcSession, session: str) -> list[str]:
    messages = client.call("session.history", {"session_id": session})["messages"]
    found: list[str] = []
    for msg in messages:
        if msg.get("role") != "atlas":
            continue
        sent_parts = [part for part in msg.get("parts", []) if part.get("kind") == "message"]
        if sent_parts:
            found.extend(str(part.get("content", "")) for part in sent_parts)
        elif msg.get("text"):
            found.append(str(msg["text"]))
    return found


def settled(
    client: RpcSession,
    session: str,
    *,
    epoch: str,
    every: float = POLL_EVERY,
    turn_timeout: float = TURN_TIMEOUT,
) -> tuple[list[Json], bool]:
    collected: list[Json] = []
    deadline = time.monotonic() + turn_timeout
    last_seen = 0
    quiet = 0
    saw_truncated = False
    needs_reconnect = False
    consecutive_disconnects = 0
    while True:
        try:
            if needs_reconnect:
                replayed, truncated, latest_seq = client.reconnect(session, epoch, last_seen)
                last_seen = _collect_events(
                    replayed, collected, session=session, last_seen=last_seen
                )
                if truncated:
                    saw_truncated = True
                    last_seen = max(last_seen, latest_seq)
                needs_reconnect = False
            batch = client.rpc.received()
            last_seen = _collect_events(batch, collected, session=session, last_seen=last_seen)
            tasks = client.rpc.call("task.list", {"session_id": session})["tasks"]
            working = any(
                task["status"] in {"ready", "running"}
                or (task["status"] == "waiting" and task.get("wait_reason") in _ACTIVE_WAIT_REASONS)
                for task in tasks
            )
            has_complete = any(event["type"] == "message.complete" for event in collected)
            consecutive_disconnects = 0
        except WebSocketDisconnect:
            consecutive_disconnects += 1
            if consecutive_disconnects > MAX_RECONNECT_ATTEMPTS:
                raise
            if time.monotonic() >= deadline:
                break
            needs_reconnect = True
            quiet = 0
            time.sleep(min(every, 0.05))
            continue
        if not working and not batch and (has_complete or saw_truncated or quiet >= 2):
            quiet += 1
            if quiet >= 2:
                break
        elif not working and not batch and tasks:
            quiet += 1
        else:
            quiet = 0
        if time.monotonic() >= deadline:
            break
        time.sleep(every)
    return collected, saw_truncated
