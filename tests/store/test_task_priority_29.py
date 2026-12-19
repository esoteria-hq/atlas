"""Task queue priority tiers: live interactive user turns strictly preempt hidden chat wakes,
aged background tasks, and fresh background work."""

from __future__ import annotations

import sqlite3
from contextlib import closing

from atlas.store import sessions, tasks
from atlas.store.db import connect

NOW = 10_000.0


def _seed_task(
    database: sqlite3.Connection,
    *,
    session_id: str,
    instruction: str,
    trigger: str,
    created_at: float,
    queue_order: int = 0,
    display_metadata: sessions.DisplayMetadata | None = None,
    status: str = "ready",
    lease_until: float = 0.0,
    stop_requested: int = 0,
) -> tasks.Task:
    if sessions.find_session(database, session_id) is None:
        source = trigger if trigger in ("chat", "compose") else "job"
        sessions.create_session(database, session_id, source=source, model="gpt-5", now=created_at)
    message_id = sessions.add_message(
        database,
        session_id,
        sessions.Message(
            "user",
            instruction,
            display_metadata=display_metadata or sessions.DisplayMetadata(),
        ),
        now=created_at,
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction=instruction,
        trigger=trigger,
        toolset="chat" if trigger in ("chat", "compose") else "proactive",
        owner="engine-1",
        now=created_at,
    )
    database.execute(
        "UPDATE tasks SET status=?,owner=?,lease_until=?,queue_order=?,stop_requested=? WHERE id=?",
        (
            status,
            None if status == "ready" else "engine-old",
            lease_until,
            queue_order,
            stop_requested,
            task.id,
        ),
    )
    database.commit()
    loaded = tasks.find(database, task.id)
    assert loaded is not None
    return loaded


def test_interactive_user_turns_strictly_preempt_hidden_wakes_and_aged_background() -> None:
    with closing(connect()) as db:
        fresh_event = _seed_task(
            db,
            session_id="s-fresh-event",
            instruction="Check feed",
            trigger="event",
            created_at=NOW - 10,
            queue_order=0,
        )
        fresh_job = _seed_task(
            db,
            session_id="s-fresh-job",
            instruction="Run routine",
            trigger="job",
            created_at=NOW - 5,
            queue_order=1,
        )
        fresh_round = _seed_task(
            db,
            session_id="s-fresh-round",
            instruction="Hourly round",
            trigger="round",
            created_at=NOW - 2,
            queue_order=2,
        )
        aged_bg = _seed_task(
            db,
            session_id="s-aged-bg",
            instruction="Old proactive check",
            trigger="event",
            created_at=NOW - 600,
            queue_order=1,
        )
        hidden_wake = _seed_task(
            db,
            session_id="s-hidden-wake",
            instruction="Subagent finished",
            trigger="chat",
            created_at=NOW - 100,
            queue_order=2,
            display_metadata=sessions.DisplayMetadata(hidden=True),
        )
        live_chat = _seed_task(
            db,
            session_id="s-live-chat",
            instruction="What is Acme's renewal date?",
            trigger="chat",
            created_at=NOW - 1,
            queue_order=50,
        )
        live_compose = _seed_task(
            db,
            session_id="s-live-compose",
            instruction="Reply briefly to Dana",
            trigger="compose",
            created_at=NOW,
            queue_order=60,
        )

        ordered = [task.id for task in tasks.ready(db, now=NOW)]

        assert ordered == [
            live_chat.id,
            live_compose.id,
            aged_bg.id,
            hidden_wake.id,
            fresh_event.id,
            fresh_job.id,
            fresh_round.id,
        ]


def test_aged_background_still_preempts_fresh_background_without_preempting_live_chat() -> None:
    with closing(connect()) as db:
        fresh_bg = _seed_task(
            db,
            session_id="s-fresh-bg",
            instruction="Fresh routine",
            trigger="event",
            created_at=NOW - 10,
            queue_order=0,
        )
        aged_bg = _seed_task(
            db,
            session_id="s-aged-bg",
            instruction="Starved routine",
            trigger="job",
            created_at=NOW - 301,
            queue_order=5,
        )
        live_chat = _seed_task(
            db,
            session_id="s-live-chat",
            instruction="User asks a question",
            trigger="chat",
            created_at=NOW - 1,
            queue_order=10,
        )

        ordered = [task.id for task in tasks.ready(db, now=NOW)]

        assert ordered == [live_chat.id, aged_bg.id, fresh_bg.id]


def test_hidden_chat_wake_yields_to_live_user_chat_and_beats_fresh_background() -> None:
    with closing(connect()) as db:
        hidden_wake = _seed_task(
            db,
            session_id="s-hidden",
            instruction="Card wake",
            trigger="chat",
            created_at=NOW - 400,
            queue_order=0,
            display_metadata=sessions.DisplayMetadata(hidden=True, from_atlas=True),
        )
        fresh_bg = _seed_task(
            db,
            session_id="s-bg",
            instruction="Fresh background work",
            trigger="event",
            created_at=NOW - 5,
            queue_order=1,
        )
        live_chat = _seed_task(
            db,
            session_id="s-user",
            instruction="Live message",
            trigger="chat",
            created_at=NOW - 1,
            queue_order=10,
        )

        ordered = [task.id for task in tasks.ready(db, now=NOW)]

        assert ordered == [live_chat.id, hidden_wake.id, fresh_bg.id]


def test_out_of_band_visible_user_turn_and_expired_lease_chat_stay_tier_zero() -> None:
    with closing(connect()) as db:
        aged_bg = _seed_task(
            db,
            session_id="s-aged",
            instruction="Aged event",
            trigger="event",
            created_at=NOW - 500,
            queue_order=0,
        )
        hidden_wake = _seed_task(
            db,
            session_id="s-hidden",
            instruction="Hidden wake",
            trigger="chat",
            created_at=NOW - 50,
            queue_order=1,
            display_metadata=sessions.DisplayMetadata(hidden=True),
        )
        visible_oob = _seed_task(
            db,
            session_id="s-oob",
            instruction="Mid-turn user message",
            trigger="chat",
            created_at=NOW - 2,
            queue_order=20,
            display_metadata=sessions.DisplayMetadata(hidden=False, out_of_band=True),
        )
        expired_chat = _seed_task(
            db,
            session_id="s-expired",
            instruction="Recovered live chat",
            trigger="chat",
            created_at=NOW - 1,
            queue_order=25,
            status="running",
            lease_until=NOW - 1,
        )
        _seed_task(
            db,
            session_id="s-stopped",
            instruction="Stopped live chat",
            trigger="chat",
            created_at=NOW - 10,
            queue_order=0,
            stop_requested=1,
        )

        ordered = [task.id for task in tasks.ready(db, now=NOW)]

        assert ordered == [visible_oob.id, expired_chat.id, aged_bg.id, hidden_wake.id]
