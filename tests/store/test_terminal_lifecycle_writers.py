"""Hypothesis stateful writer suites covering recordings, demos, connections, and terminal rows."""

from __future__ import annotations

import sqlite3
from collections import Counter
from typing import ClassVar, Literal

from hypothesis import strategies as st
from hypothesis.stateful import initialize

from atlas.store import (
    approvals,
    chat_areas,
    connect_cards,
    connections,
    coordinator_reports,
    demonstrations,
    failed_yeses,
    meetings,
    rolodex_notes,
    rounds,
    runs,
    secret_requests,
    sent_messages,
    sessions,
    tasks,
    traces,
    write_ups,
)
from atlas.store.lifecycles import CONNECT_CARDS, RECORDINGS
from atlas.store.routine_stuck import Stuck
from atlas.store.traces import Output
from atlas.store.usage import Usage
from tests.store.test_lifecycle_writers import Writers, in_random_order, moves_to, writer
from tests.store.test_remaining_lifecycle_writers import create_card, seed_task


class RecordingDemoConnectionWriters(Writers):
    """Drives RECORDINGS, WRITE_UP_PARTS, CONNECTIONS, DEMONSTRATIONS, and COORDINATOR_REPORTS."""

    lifecycle = RECORDINGS
    moves = {
        "move_recording": (
            moves_to(("pending", "failed"), "transcribing")
            | moves_to(("transcribing",), "ready")
            | moves_to(("transcribing",), "pending")
            | moves_to(("transcribing",), "failed")
            | moves_to(("failed",), "pending")
        ),
    }
    promises = ("declared", "own moves")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.task_id = ""
        self.recording_id: str | None = None
        self.meeting_id: str | None = None
        self.write_up_id = "wu-1"
        self.write_up_ready = False
        self.conn: connections.Connection | None = None
        self.demo_id: str | None = None
        self.reported = False

    @initialize()
    def seed_task(self) -> None:
        self.task_id = seed_task(self.database, self.session, "e-1", self.now).id

    @writer()
    def register_recording(self) -> None:
        if self.recording_id is not None:
            return
        self.now += 1.0
        rec = meetings.register(
            self.database,
            {
                "recording_id": "rec-1",
                "sha256": "abc123",
                "title": "Weekly sync",
                "started_at": "2026-01-01T10:00:00Z",
                "ended_at": "2026-01-01T10:30:00Z",
            },
        )
        self.recording_id = str(rec["id"])
        self.meeting_id = str(rec["meeting_id"])
        self.ids.append(self.recording_id)
        self.database.execute(
            "INSERT INTO briefs(id,kind,occurrence,meeting_id,for_date,title,meeting_title,"
            "created_at,task_id,skill_id,skill_version,body,transcript_json)"
            " VALUES(?,'post',?,?,'2026-01-01','Weekly sync','Weekly sync',?,?,'s','1','','[]')",
            (self.write_up_id, self.write_up_id, self.meeting_id, self.now, self.task_id),
        )

    @writer(state=st.sampled_from(["pending", "transcribing", "ready", "failed"]))
    def move_recording(self, state: Literal["pending", "transcribing", "ready", "failed"]) -> None:
        if self.recording_id is None:
            return
        meetings.set_recording(self.database, self.recording_id, state)

    @writer(failed=st.booleans())
    def write_up_move(self, failed: bool) -> None:
        if self.meeting_id is None:
            return
        self.now += 1.0
        if failed:
            write_ups.keep_failed(
                self.database, self.write_up_id, now=self.now, retry_at=self.now + 60.0
            )
            return
        parts = write_ups.WriteUpParts(
            write_up_id=self.write_up_id,
            summary="Summary",
            decisions=[],
            risks=[],
            promises=[],
            unbacked=[],
        )
        try:
            write_ups.keep(self.database, self.meeting_id, parts, now=self.now)
            self.write_up_ready = True
        except sqlite3.IntegrityError:
            assert self.write_up_ready

    @writer()
    def save_conn(self) -> None:
        self.now += 1.0
        self.conn = connections.save_connection(
            self.database,
            provider="google",
            address="user@example.com",
            name="User",
            scopes=("mail",),
            now=self.now,
        )

    @writer()
    def break_conn(self) -> None:
        if self.conn is None:
            return
        connections.mark_needs_reconnect(self.database, self.conn, "expired")

    @writer()
    def create_demo(self) -> None:
        if self.demo_id is not None:
            return
        self.now += 1.0
        demonstrations.create(
            self.database,
            id="demo-1",
            session_id=self.session,
            task_id=self.task_id,
            epoch=1,
            goal="Show workflow",
            state="recording",
            started_at=self.now,
            deadline=self.now + 60.0,
        )
        self.demo_id = "demo-1"

    @writer(state=st.sampled_from(["captured", "learning", "failed", "cancelled"]))
    def change_demo(self, state: Literal["captured", "learning", "failed", "cancelled"]) -> None:
        if self.demo_id is None:
            return
        self.now += 1.0
        allowed: dict[
            str, tuple[Literal["recording", "captured", "learning", "failed", "cancelled"], ...]
        ] = {
            "captured": ("recording", "captured"),
            "learning": ("captured",),
            "failed": ("recording", "captured", "learning"),
            "cancelled": ("recording", "captured", "learning", "failed", "cancelled"),
        }
        demonstrations.change(
            self.database,
            self.demo_id,
            states=allowed[state],
            state=state,
        )

    @writer(kind=st.sampled_from(["done", "stuck", "failed", "answered"]))
    def report_coord(self, kind: str) -> None:
        self.now += 1.0
        blocker = Stuck(reason="Needs reconnect", fix="connect", connector="google")
        if kind == "done":
            if not self.reported:
                coordinator_reports.report(self.database, self.task_id, "done", self.now)
                self.reported = True
        elif kind == "stuck":
            coordinator_reports.stuck(self.database, self.task_id, blocker, self.now)
            self.reported = True
        elif kind == "failed":
            coordinator_reports.failed(self.database, self.task_id, blocker, self.now)
            self.reported = True
        elif self.reported:
            coordinator_reports.answered(self.database, self.task_id, "Resolved", self.now)


class TerminalLifecycleWriters(Writers):
    """Drives terminal/set-once lifecycles: cards, secrets, notes, runs, traces, areas, steps."""

    lifecycle = CONNECT_CARDS
    ended = ("connected", "not_now")
    moves = {
        "connect_card_flow": (
            moves_to(("waiting",), "connected") | moves_to(("waiting",), "not_now")
        ),
    }
    promises = ("declared", "own moves", "ended stays ended")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.connect_id: str | None = None
        self.secret_id: str | None = None
        self.note_id: str | None = None
        self.note_settled = False
        self.run_id: str | None = None
        self.begun_trace: traces.Begun | None = None
        self.task: tasks.Task | None = None
        self.card: approvals.Card | None = None
        self.message_id: int | None = None

    @writer(settle_state=st.sampled_from(["connected", "not_now"]))
    def connect_card_flow(self, settle_state: Literal["connected", "not_now"]) -> None:
        self.now += 1.0
        if self.connect_id is None:
            self.connect_id = connect_cards.ask(
                self.database,
                session_id=self.session,
                tool_call_id="tc-conn",
                connector="google",
                why="read mail",
                now=self.now,
            ).id
            self.ids.append(self.connect_id)
        else:
            connect_cards.settle(self.database, self.connect_id, settle_state, self.now)

    @writer(settle_state=st.sampled_from(["saved", "declined", "ended"]))
    def secret_request_flow(self, settle_state: Literal["saved", "declined", "ended"]) -> None:
        self.now += 1.0
        if self.secret_id is None:
            self.secret_id = secret_requests.ask(
                self.database,
                session_id=self.session,
                tool_call_id="tc-sec",
                task_id=None,
                name="API_KEY",
                label="API key",
                description="Need key",
                now=self.now,
            ).id
        else:
            secret_requests.settle(self.database, self.secret_id, settle_state, self.now)

    @writer(outcome=st.sampled_from(["applied", "rejected"]))
    def rolodex_note_flow(self, outcome: Literal["applied", "rejected"]) -> None:
        self.now += 1.0
        if self.note_id is None:
            self.note_id = rolodex_notes.leave(
                self.database,
                about="Acme",
                kind="company",
                claim="HQ in Austin",
                words="HQ in Austin",
                source="chat",
                left_by="users_run",
                now=self.now,
                session_id=self.session,
            ).id
        else:
            try:
                rolodex_notes.settle(
                    self.database, self.note_id, outcome, why="checked", reading="ok", now=self.now
                )
                self.note_settled = True
            except rolodex_notes.NotPending:
                assert self.note_settled

    @writer(ending=st.sampled_from(["answered", "waiting", "stopped", "failed", "cancelled"]))
    def run_and_trace_flow(
        self, ending: Literal["answered", "waiting", "stopped", "failed", "cancelled"]
    ) -> None:
        self.now += 1.0
        if self.run_id is None:
            self.run_id = runs.begin(
                self.database,
                session_id=self.session,
                task_id=None,
                trigger="user",
                toolset="chat",
                surface="desktop",
                prompt_version="v1",
                model="test-model",
                now=self.now,
            ).id
            self.begun_trace = traces.begin(
                self.database, {"messages": []}, model="test-model", now=self.now
            )
        else:
            runs.end(
                self.database,
                self.run_id,
                ending=ending,
                detail=None,
                usage=Usage(),
                now=self.now,
            )
            if self.begun_trace is not None:
                traces.ended(
                    self.begun_trace,
                    status="answered",
                    output=Output(text="hi"),
                    usage=Usage(),
                    first_token_at=self.now,
                    now=self.now,
                )
                self.begun_trace = None

    @writer(area=st.sampled_from(["make", "sales", "marketing", "finance", "operations"]))
    def work_area_and_steps(
        self, area: Literal["make", "sales", "marketing", "finance", "operations"]
    ) -> None:
        self.now += 1.0
        chat_areas.place(self.database, self.session, area)
        if self.task is None:
            self.task = seed_task(self.database, self.session, "e-1", self.now)
            tasks.start_step(self.database, self.task, "call-1", "search", "{}")
        else:
            tasks.complete_step(self.database, self.task, "call-1", "{}")
            tasks.uncertain_steps(self.database, self.task)

    @writer(action=st.sampled_from(["settle", "claim", "not_tried", "moved_on", "round", "msg"]))
    def failed_yes_and_inserts(self, action: str) -> None:
        self.now += 1.0
        if self.card is None:
            self.card = create_card(self.database, self.session, "tc-failed-yes", self.now)
        if action == "settle":
            failed_yeses.settle(self.database, self.card, now=self.now, can_tell=True)
        elif action == "claim":
            failed_yeses.claim(self.database, self.card.id, self.now)
        elif action == "not_tried":
            failed_yeses.not_tried(self.database, self.card.id, "skipped", now=self.now)
        elif action == "moved_on":
            failed_yeses.moved_on(self.database, self.card.id, now=self.now)
        elif action == "round":
            rounds.skipped(self.database, f"occ-{int(self.now)}", self.now, "quiet", now=self.now)
        elif action == "msg":
            if self.message_id is None:
                self.message_id = sessions.add_message(
                    self.database,
                    self.session,
                    sessions.Message("user", "Sent message"),
                    now=self.now,
                )
            sent_messages.record(
                self.database, self.session, f"cm-{int(self.now)}", self.message_id, "streaming"
            )


def test_recording_demo_connection_writers_follow_lifecycle() -> None:
    in_random_order(RecordingDemoConnectionWriters)


def test_terminal_lifecycle_writers_follow_lifecycle() -> None:
    in_random_order(TerminalLifecycleWriters)
