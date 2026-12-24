"""Tests for smart visual rules, tag parsing, reconciliation, and WriteUpReader integration."""

import asyncio
import hashlib
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime

from atlas.api.write_up_parts import INSTRUCTIONS, WriteUpReader
from atlas.api.write_up_visual_rules import (
    SCREEN_VISUAL_RULES,
    ParsedVisualTag,
    format_visual_inventory,
    parse_visual_tags,
    reconcile_visual_summary,
)
from atlas.harness.openai_transport import ModelReply, ModelRequest
from atlas.one_off_tasks import OneOffTasks
from atlas.side_model import SideModel
from atlas.store import meeting_visuals, meetings, sessions, tasks, write_ups
from atlas.store.db import connect, transaction
from atlas.store.meeting_visuals import MeetingVisual
from atlas.store.write_ups import Unread
from tests.fakes.clock import MovableClock


def _frame(tag: str, at_sec: float, caption: str = "") -> MeetingVisual:
    return MeetingVisual(
        recording_id="00000000-0000-4000-8000-000000000001",
        tag=tag,
        at_sec=at_sec,
        caption=caption,
        media_type="image/png",
        sha256=hashlib.sha256(tag.encode()).hexdigest(),
        width=1280,
        height=720,
        kept=False,
    )


def test_parse_visual_tags_supports_full_short_and_bare_forms_case_insensitively() -> None:
    text = (
        "- Signups grew [screen S7 at 12:34 - weekly signups line chart]\n"
        "- Architecture [Screen s12 - ingestion pipeline diagram]\n"
        "- Pricing [SCREEN S3]"
    )
    tags = parse_visual_tags(text)
    assert tags == [
        ParsedVisualTag(
            raw="[screen S7 at 12:34 - weekly signups line chart]",
            tag="S7",
            at_text="12:34",
            caption="weekly signups line chart",
            start=15,
            end=63,
        ),
        ParsedVisualTag(
            raw="[Screen s12 - ingestion pipeline diagram]",
            tag="S12",
            at_text="",
            caption="ingestion pipeline diagram",
            start=79,
            end=120,
        ),
        ParsedVisualTag(
            raw="[SCREEN S3]",
            tag="S3",
            at_text="",
            caption="",
            start=131,
            end=142,
        ),
    ]


def test_reconcile_strips_hallucinated_tags_and_normalizes_true_timestamps() -> None:
    available = [
        _frame("S1", 195.0, "stored caption"),
        _frame("S7", 754.9, "old caption"),
    ]
    summary = (
        "- Weekly signups rose 20% [screen s7 at 99:99 - weekly signups line chart]\n"
        "- Ghost chart [screen S99 at 01:00 - hallucinated]\n"
        "- Zero tag [screen S0 - invalid]\n"
        "- Fallback caption [screen S1]"
    )

    cleaned, kept = reconcile_visual_summary(summary, available)

    assert cleaned == (
        "- Weekly signups rose 20% [screen S7 at 12:34 - weekly signups line chart]\n"
        "- Ghost chart\n"
        "- Zero tag\n"
        "- Fallback caption [screen S1 at 03:15 - stored caption]"
    )
    assert [(v.tag, v.caption, v.kept) for v in kept] == [
        ("S7", "weekly signups line chart", True),
        ("S1", "stored caption", True),
    ]


def test_reconcile_enforces_one_tag_per_line_and_deduplicates_across_summary() -> None:
    available = [
        _frame("S1", 60.0, "signup funnel"),
        _frame("S2", 120.0, "retention curve"),
        _frame("S3", 180.0, "pricing table"),
    ]
    summary = (
        "- Funnel and retention [screen S1 - funnel] [screen S2 - retention]\n"
        "- Repeated funnel [screen S1 - funnel again]\n"
        "- Hallucinated first [screen S88 - fake] [screen S3 - pricing table]."
    )

    cleaned, kept = reconcile_visual_summary(summary, available)

    assert cleaned == (
        "- Funnel and retention [screen S1 at 01:00 - funnel]\n"
        "- Repeated funnel\n"
        "- Hallucinated first [screen S3 at 03:00 - pricing table]."
    )
    assert [v.tag for v in kept] == ["S1", "S3"]


def test_format_visual_inventory_lists_timestamps_and_captions() -> None:
    inventory = format_visual_inventory(
        [_frame("S1", 195.0, "signups line chart"), _frame("S2", 62.0, "")]
    )
    assert inventory == "- S1 at 03:15 — signups line chart\n- S2 at 01:02"


class _StubTransport:
    def __init__(self, reply_payload: dict[str, object]) -> None:
        self.reply_payload = reply_payload
        self.requests: list[ModelRequest] = []

    async def reply(self, request: ModelRequest) -> ModelReply:
        self.requests.append(request)
        return ModelReply(
            model="test-model",
            text=json.dumps(self.reply_payload),
        )


def _seed_meeting_and_write_up(database: sqlite3.Connection) -> tuple[str, str, Unread]:
    recording_id = str(uuid.uuid4())
    registered = meetings.register(
        database,
        {
            "recording_id": recording_id,
            "title": "Growth review",
            "started_at": "2026-12-24T10:00:00Z",
            "ended_at": "2026-12-24T10:30:00Z",
            "sha256": hashlib.sha256(b"audio").hexdigest(),
        },
    )
    meeting_id = str(registered["meeting_id"])
    write_up_id = f"wu-{uuid.uuid4().hex[:8]}"
    transcript: list[dict[str, object]] = [
        {"at_sec": 195.0, "speaker": "You", "text": "Signups rose 20 percent this week."}
    ]
    session_id = f"sess-{uuid.uuid4().hex[:8]}"
    sessions.create_session(database, session_id, source="chat", model="test-model", now=100.0)
    sessions.add_message(database, session_id, sessions.Message("user", "Write up"), now=100.0)
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=1,
        instruction="Write up",
        trigger="chat",
        toolset="chat",
        owner="runner",
        now=100.0,
    )
    with transaction(database):
        database.execute(
            "INSERT INTO briefs (id, kind, occurrence, meeting_id, for_date, title, created_at,"
            " task_id, skill_id, skill_version, body, stale, transcript_json)"
            " VALUES (?, 'post', ?, ?, '2026-12-24', 'Growth review', ?, ?, 'post', '1',"
            " ?, 0, ?)",
            (
                write_up_id,
                write_up_id,
                meeting_id,
                100.0,
                task.id,
                "## Summary\nSignups rose.",
                json.dumps(transcript),
            ),
        )
    return (
        meeting_id,
        recording_id,
        Unread(write_up_id, meeting_id, "## Summary\nSignups rose.", transcript),
    )


def test_write_up_reader_adds_zero_extra_tokens_when_no_frames_exist() -> None:
    with closing(connect()) as db:
        meeting_id, _, unread = _seed_meeting_and_write_up(db)
        transport = _StubTransport(
            {
                "summary": "Signups rose 20 percent.",
                "decisions": [],
                "risks": [],
                "promises": [],
                "moments": [],
            }
        )
        reader = WriteUpReader(
            db,
            SideModel(transport=transport, effort="low"),  # pyright: ignore[reportArgumentType] - stub transport implements reply()
            MovableClock(datetime(2026, 12, 24, 11, 0, tzinfo=UTC)),
            OneOffTasks(),
        )
        asyncio.run(reader.read(unread))

        assert len(transport.requests) == 1
        req = transport.requests[0]
        assert req.instructions == INSTRUCTIONS
        assert "SCREEN_FRAMES" not in req.history[0].content
        parts = write_ups.of_meeting(db, meeting_id)
        assert parts is not None
        assert parts.summary == "Signups rose 20 percent."


def test_write_up_reader_injects_rules_reconciles_tags_and_marks_kept_visuals() -> None:
    with closing(connect()) as db:
        meeting_id, recording_id, unread = _seed_meeting_and_write_up(db)
        meeting_visuals.save(
            db,
            MeetingVisual(
                recording_id=recording_id,
                tag="S1",
                at_sec=195.0,
                caption="raw frame 1",
                media_type="image/png",
                sha256=hashlib.sha256(b"img1").hexdigest(),
                width=1280,
                height=720,
                kept=False,
            ),
            now=100.0,
        )
        meeting_visuals.save(
            db,
            MeetingVisual(
                recording_id=recording_id,
                tag="S2",
                at_sec=300.0,
                caption="agenda text slide",
                media_type="image/png",
                sha256=hashlib.sha256(b"img2").hexdigest(),
                width=1280,
                height=720,
                kept=False,
            ),
            now=101.0,
        )
        transport = _StubTransport(
            {
                "summary": (
                    "- Weekly signups rose 20% [screen s1 at 99:00 - weekly signups chart]\n"
                    "- Hallucinated [screen S42 - fake]"
                ),
                "decisions": [],
                "risks": [],
                "promises": [],
                "moments": [],
            }
        )
        reader = WriteUpReader(
            db,
            SideModel(transport=transport, effort="low"),  # pyright: ignore[reportArgumentType] - stub transport implements reply()
            MovableClock(datetime(2026, 12, 24, 11, 0, tzinfo=UTC)),
            OneOffTasks(),
        )
        asyncio.run(reader.read(unread))

        req = transport.requests[0]
        assert SCREEN_VISUAL_RULES in req.instructions
        assert "S1 at 03:15 — raw frame 1" in req.history[0].content
        assert "S2 at 05:00 — agenda text slide" in req.history[0].content

        parts = write_ups.of_meeting(db, meeting_id)
        assert parts is not None
        assert parts.summary == (
            "- Weekly signups rose 20% [screen S1 at 03:15 - weekly signups chart]\n- Hallucinated"
        )
        kept = meeting_visuals.of_recording(db, recording_id, kept_only=True)
        assert [(v.tag, v.caption, v.kept) for v in kept] == [("S1", "weekly signups chart", True)]
        s2 = meeting_visuals.get(db, recording_id, "S2")
        assert s2 is not None and s2.kept is False
