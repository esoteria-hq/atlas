"""Store-level records and queries for the weekly skill review."""

import json
import sqlite3
from typing import Any

import pytest

from atlas.store import (
    approvals as cards,
)
from atlas.store import (
    jobs,
    run_marks,
    runs,
    sessions,
    skill_review,
    tasks,
    traces,
)
from atlas.store.db import transaction
from atlas.store.display_metadata import DisplayMetadata
from atlas.store.run_kind import DISCUSSIONS
from atlas.store.sessions import Message, ToolCall
from atlas.store.skill_review import Moment, Request

DAY = 86_400


def _root_chat(
    database: sqlite3.Connection,
    session_id: str,
    user_text: str,
    *,
    at: float,
) -> tuple[tasks.Task, str]:
    sessions.create_session(database, session_id, source="chat", model="m", now=at)
    message_id = sessions.add_message(database, session_id, Message("user", user_text), now=at)
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction=user_text,
        trigger="chat",
        toolset="chat",
        owner="owner",
        now=at,
    )
    run = runs.begin(
        database,
        session_id=session_id,
        task_id=task.id,
        trigger="chat",
        toolset="chat",
        surface="chat",
        prompt_version=None,
        model="m",
        now=at,
    )
    return task, run.id


def _record_trace(
    database: sqlite3.Connection,
    run_id: str,
    call_id: str,
    name: str,
    arguments: str,
    output: str,
    *,
    ok: int,
    summary: str,
    at: float,
) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO trace_tool_calls"
            " (run_id, call_id, name, arguments, output, ok, failed_in_its_result, summary,"
            "  started_at, ended_at)"
            " VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?)",
            (run_id, call_id, name, arguments, output, ok, summary, at, at),
        )


def _add_child_knowledge_work(database: sqlite3.Connection, parent_task_id: str) -> tasks.Task:
    sessions.create_session(database, "child-kw", source="job", model="m", now=102.0)
    child_msg = sessions.add_message(
        database, "child-kw", Message("user", "Internal delegation prompt"), now=102.0
    )
    child_task = tasks.begin(
        database,
        session_id="child-kw",
        message_id=child_msg,
        instruction="Internal delegation prompt",
        trigger="job",
        toolset="child",
        owner="owner",
        parent_id=parent_task_id,
        subagent_type="knowledgeWork",
        now=102.0,
    )
    child_run = runs.begin(
        database,
        session_id="child-kw",
        task_id=child_task.id,
        trigger="job",
        toolset="child",
        surface=None,
        prompt_version=None,
        model="m",
        now=102.0,
    )
    sessions.add_message(
        database,
        "child-kw",
        Message(
            "assistant",
            "",
            tool_calls=(
                ToolCall("c-skill", "Skill", '{"name": "deck-builder"}'),
                ToolCall("c-ok", "SearchRolodex", '{"words": "Acme"}'),
                ToolCall("c-fail", "crm_lookup", '{"company": "Acme"}'),
            ),
        ),
        now=102.5,
    )
    sessions.add_message(
        database,
        "child-kw",
        Message(
            "tool",
            json.dumps({"name": "deck-builder", "version": "v1"}),
            tool_call_id="c-skill",
            tool_name="Skill",
        ),
        now=102.6,
    )
    sessions.add_message(
        database,
        "child-kw",
        Message("tool", '{"hits": []}', tool_call_id="c-ok", tool_name="SearchRolodex"),
        now=102.7,
    )
    sessions.add_message(
        database,
        "child-kw",
        Message(
            "tool", '{"error": "CRM rate limit"}', tool_call_id="c-fail", tool_name="crm_lookup"
        ),
        now=102.8,
    )
    _record_trace(
        database,
        child_run.id,
        "c-ok",
        "SearchRolodex",
        '{"words": "Acme"}',
        '{"hits": []}',
        ok=1,
        summary="Searched",
        at=102.7,
    )
    _record_trace(
        database,
        child_run.id,
        "c-fail",
        "crm_lookup",
        '{"company": "Acme"}',
        '{"error": "CRM rate limit"}',
        ok=0,
        summary="CRM rate limit",
        at=102.8,
    )
    run_marks.flag_tool_failure(database, child_run.id, now=102.8)
    return child_task


def _add_grandchild_skill(database: sqlite3.Connection, parent_task_id: str) -> None:
    sessions.create_session(database, "grandchild-kw", source="job", model="m", now=103.0)
    gc_msg = sessions.add_message(database, "grandchild-kw", Message("user", "Subtask"), now=103.0)
    tasks.begin(
        database,
        session_id="grandchild-kw",
        message_id=gc_msg,
        instruction="Subtask",
        trigger="job",
        toolset="child",
        owner="owner",
        parent_id=parent_task_id,
        subagent_type="knowledgeWork",
        now=103.0,
    )
    sessions.add_message(
        database,
        "grandchild-kw",
        Message(
            "tool",
            json.dumps({"name": "chart-maker", "version": "v2"}),
            tool_call_id="gc-skill",
            tool_name="Skill",
        ),
        now=103.5,
    )


def test_from_atlas_message_in_old_chat_does_not_pull_chat_into_this_week(
    database: sqlite3.Connection,
) -> None:
    _root_chat(database, "old-chat", "Draft the Q1 update", at=100.0)
    sessions.add_message(
        database,
        "old-chat",
        Message(
            "user",
            "Atlas carried this reminder in",
            display_metadata=DisplayMetadata(from_atlas=True),
        ),
        now=1_000.0,
    )
    _root_chat(database, "recent-chat", "Draft the Q2 update", at=1_000.0)

    found = skill_review.requests_since(database, 500.0, sorted(DISCUSSIONS))

    assert [req.session_id for req in found] == ["recent-chat"]


def test_child_subagent_skill_loads_and_failed_steps_included_in_root_request(
    database: sqlite3.Connection,
) -> None:
    root_task, _ = _root_chat(database, "root-chat", "Build a Q4 renewal deck", at=100.0)
    sessions.add_message(
        database,
        "root-chat",
        Message("assistant", "", tool_calls=(ToolCall("call-task", "Task", "{}"),)),
        now=101.0,
    )
    sessions.add_message(
        database,
        "root-chat",
        Message("tool", '{"status": "done"}', tool_call_id="call-task", tool_name="Task"),
        now=105.0,
    )
    child_task = _add_child_knowledge_work(database, root_task.id)
    _add_grandchild_skill(database, child_task.id)
    sessions.add_message(
        database,
        "root-chat",
        Message(
            "assistant",
            "Here is your Q4 renewal deck.",
            display_metadata=DisplayMetadata(sent=True),
        ),
        now=106.0,
    )
    sessions.add_message(
        database, "root-chat", Message("user", "Add a summary slide at the start"), now=107.0
    )

    [req] = skill_review.requests_since(database, 50.0, sorted(DISCUSSIONS))

    assert req.session_id == "root-chat"
    assert req.skills == ("deck-builder", "chart-maker")
    assert req.words == ("Build a Q4 renewal deck", "Add a summary slide at the start")
    failed_steps = [m for m in req.moments if m.who == "step" and m.failed]
    assert len(failed_steps) == 1
    assert failed_steps[0].tool == "crm_lookup"
    assert failed_steps[0].text == "CRM rate limit"
    assert not any(m.who == "step" and m.tool == "SearchRolodex" for m in req.moments)
    assert "tool_failure" in req.marks
    assert req.fell_short is True


def test_failed_card_press_surfaces_as_failed_step_and_dismissed_does_not(
    database: sqlite3.Connection,
) -> None:
    _, run_id = _root_chat(database, "card-chat", "Send the renewal email", at=100.0)
    sessions.add_message(
        database,
        "card-chat",
        Message("assistant", "Ready to send.", display_metadata=DisplayMetadata(sent=True)),
        now=101.0,
    )
    traces.card_pressed(
        database,
        run_id,
        call_id=f"{traces.CARD_PRESS}c1:102.0",
        name="email.send",
        arguments='{"to": "dana@acme.com"}',
        output=json.dumps({"status": "failed", "problem": "550 Relay denied", "ran": True}),
        ok=False,
        summary="Failed on its card's press: 550 Relay denied",
        started_at=102.0,
        now=102.5,
        final=True,
    )
    traces.card_pressed(
        database,
        run_id,
        call_id="card_press:c2:103.0",
        name="slack.send",
        arguments='{"channel": "#deals"}',
        output=json.dumps({"error": "channel_not_found"}),
        ok=False,
        summary="",
        started_at=103.0,
        now=103.5,
        final=True,
    )
    traces.card_pressed(
        database,
        run_id,
        call_id=f"{traces.CARD_PRESS}c3:104.0",
        name="email.send",
        arguments='{"to": "bob@acme.com"}',
        output=json.dumps({"status": "dismissed", "ran": False}),
        ok=False,
        summary="Dismissed: Send email",
        started_at=104.0,
        now=104.5,
        final=True,
    )
    traces.card_pressed(
        database,
        run_id,
        call_id=f"{traces.CARD_PRESS}c4:105.0",
        name="email.send",
        arguments='{"to": "ok@acme.com"}',
        output=json.dumps({"status": "sent", "ran": True}),
        ok=True,
        summary="Carried out on its card's press: Send email",
        started_at=105.0,
        now=105.5,
        final=True,
    )
    run_marks.flag_tool_failure(database, run_id, now=102.5)

    [req] = skill_review.requests_since(database, 50.0, sorted(DISCUSSIONS))

    failed_steps = [m for m in req.moments if m.who == "step" and m.failed]
    assert [(m.tool, m.text) for m in failed_steps] == [
        ("email.send", "Failed on its card's press: 550 Relay denied"),
        ("slack.send", "channel_not_found"),
    ]
    assert "tool_failure" in req.marks


def _skill_card(
    database: sqlite3.Connection,
    *,
    action: str,
    name: str,
    status: str,
    created_at: float,
    undone_at: float | None = None,
) -> None:
    if database.execute("SELECT 1 FROM sessions WHERE id = 's-offer'").fetchone() is None:
        sessions.create_session(database, "s-offer", source="job", model="m", now=0.0)
    payload: dict[str, Any] = {"action": action, "name": name}
    card = cards.create_card(
        database,
        session_id="s-offer",
        tool_call_id=f"{action}-{name}-{created_at}",
        connection_id=None,
        account="Atlas",
        kind="skill.save",
        payload=payload,
        summary="s",
        now=created_at,
    )
    with transaction(database):
        database.execute("UPDATE approvals SET status = ? WHERE id = ?", (status, card.id))
    if undone_at is not None:
        cards.mark_undone(database, card.id, now=undone_at)


def test_offered_failed_save_uses_14_day_cooldown_not_permanent_ban(
    database: sqlite3.Connection,
) -> None:
    _skill_card(database, action="save", name="failed-save", status="failed", created_at=1_000.0)
    _skill_card(database, action="save", name="sent-save", status="sent", created_at=1_000.0)
    _skill_card(
        database, action="save", name="dismissed-save", status="dismissed", created_at=1_000.0
    )

    assert ("save", "failed-save") in skill_review.offered(database, now=1_000.0 + 7 * DAY)
    assert ("save", "failed-save") not in skill_review.offered(
        database, now=1_000.0 + skill_review.UNDO_COOLDOWN_SECONDS
    )
    assert ("save", "failed-save") not in skill_review.offered(database)
    long_later = skill_review.offered(database, now=1_000.0 + 365 * DAY)
    assert ("save", "sent-save") in long_later
    assert ("save", "dismissed-save") in long_later


def test_offered_undone_update_uses_14_day_cooldown(database: sqlite3.Connection) -> None:
    _skill_card(
        database,
        action="update",
        name="weekly-forecast",
        status="sent",
        created_at=1_000.0,
        undone_at=2_000.0,
    )

    assert ("update", "weekly-forecast") in skill_review.offered(database)
    assert ("update", "weekly-forecast") in skill_review.offered(database, now=2_000.0 + 13 * DAY)
    assert ("update", "weekly-forecast") not in skill_review.offered(
        database, now=2_000.0 + skill_review.UNDO_COOLDOWN_SECONDS
    )


@pytest.mark.parametrize(
    "ack",
    [
        "thanks",
        "Thanks!",
        "thank you",
        "Thank you.",
        "ok",
        "OK",
        "okay",
        "got it",
        "Got it!",
        "great",
        "awesome",
        "sounds good",
        "perfect",
        "  Perfect!  ",
    ],
)
def test_fell_short_ignores_trivial_acknowledgments(ack: str) -> None:
    req = Request(
        session_id="s1",
        at=100.0,
        where="chat",
        moments=(
            Moment("user", "Write the pipeline email"),
            Moment("skill", "weekly-pipeline-email"),
            Moment("atlas", "Here is the email."),
            Moment("user", ack),
        ),
        marks=(),
    )
    assert req.fell_short is False


def test_fell_short_still_triggers_on_substantive_followup_or_marks() -> None:
    corrected = Request(
        session_id="s1",
        at=100.0,
        where="chat",
        moments=(
            Moment("user", "Write the pipeline email"),
            Moment("skill", "weekly-pipeline-email"),
            Moment("atlas", "Here is the email."),
            Moment("user", "Thanks, please also add close dates"),
        ),
    )
    marked = Request(
        session_id="s2",
        at=100.0,
        where="chat",
        moments=(
            Moment("user", "Write the pipeline email"),
            Moment("skill", "weekly-pipeline-email"),
            Moment("atlas", "Here is the email."),
            Moment("user", "thanks"),
        ),
        marks=("thumbs_down",),
    )
    assert corrected.fell_short is True
    assert marked.fell_short is True


def test_cut_off_stops_running_skill_review_job(database: sqlite3.Connection) -> None:
    jobs.add_job(
        database, skill_review.JOB, skill_review.JOB, every_seconds=7 * DAY, next_run_at=100.0
    )
    claim = jobs.claim_due_job(database, now=100.0, leases={skill_review.JOB: 300.0})
    assert claim is not None
    assert jobs.still_running(database, claim.run_id) is True

    skill_review.cut_off(database, now=150.0, error="forgotten during run")

    assert jobs.still_running(database, claim.run_id) is False
    assert jobs.cut_off_from_outside(database, claim.run_id) is True
