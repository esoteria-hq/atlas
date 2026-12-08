"""Routines and Cron P1 regressions (all 6):
1. Self-hosted Gmail push with fixed gmail_route/gmail_door saves binding under that door (no 404).
2. Self-hosted polling-only allows Calendar, Drive, OneDrive, and Outlook Mail event routines.
3. DST spring-forward in schedules._previous_run / starts_at never produces a negative gap.
4. Pausing and resuming an Atlas-created (routine_automation) event routine keeps it active.
5. A stuck one-off routine past its due time stays enabled so fixing it can run it.
6. Unset rep_timezone does not permanently pin routines to UTC when the model echoes "UTC".
"""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Generator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from zoneinfo import ZoneInfo

import pytest

from atlas import config
from atlas.api import routines as routines_api
from atlas.connections import instant_google
from atlas.connections.reach import Using, reach_by_id
from atlas.integrations import google_event_bindings
from atlas.integrations.direct_broker import DirectBroker
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.integrations.microsoft import MICROSOFT_SCOPES
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import save_tokens
from atlas.proactive import scheduler, schedules
from atlas.store import (
    connections,
    db,
    routine_automation,
    routine_stuck,
    routines,
    sessions,
    tasks,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
NOW_TS = NOW.timestamp()


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[sqlite3.Connection]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_VAULT_KEY", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    with closing(db.connect()) as conn:
        yield conn


def test_r1_self_hosted_gmail_fixed_door_saves_binding_under_door(
    isolated_db: sqlite3.Connection,
) -> None:
    clock = MovableClock(NOW)
    fg = FakeGoogle(clock)
    fg.mailbox("dana@acme.com")
    acc = connections.save_connection(
        isolated_db,
        provider="google",
        address="dana@acme.com",
        name="Dana",
        scopes=tuple(GOOGLE_SCOPES),
        now=NOW_TS,
    )
    save_tokens(acc.id, fg.signed_in("dana@acme.com"))

    door = "a" * 32
    broker = DirectBroker(
        "https://hooks.example.com",
        gmail_topic="projects/p/topics/gmail",
        gmail_service_account="push@p.iam.gserviceaccount.com",
        gmail_route=door,
        http=fg.provider().http,
    )
    reach = reach_by_id(Using(isolated_db, Providers(fg.provider()), clock), acc.id)
    assert reach is not None
    asyncio.run(instant_google.install_gmail(reach, broker))

    loaded = google_event_bindings.load(door)
    assert loaded is not None
    assert loaded.callback_url == f"https://hooks.example.com/events/google/{door}"


def test_r2_self_hosted_polling_only_allows_polled_event_routines(
    rpc: Rpc, fake_google: FakeGoogle, fake_microsoft: FakeMicrosoft
) -> None:
    with closing(db.connect()) as conn:
        g_acc = connections.save_connection(
            conn,
            provider="google",
            address="dana@acme.com",
            name="Dana",
            scopes=tuple(GOOGLE_SCOPES),
            now=NOW_TS,
        )
        m_acc = connections.save_connection(
            conn,
            provider="microsoft",
            address="dana@contoso.com",
            name="Dana",
            scopes=tuple(MICROSOFT_SCOPES),
            now=NOW_TS,
        )
    save_tokens(g_acc.id, fake_google.signed_in("dana@acme.com"))
    save_tokens(m_acc.id, fake_microsoft.signed_in("dana@contoso.com"))

    for source, cid in (
        ("google.calendar", g_acc.id),
        ("google.drive", g_acc.id),
        ("graph.calendar", m_acc.id),
        ("graph.drive", m_acc.id),
        ("graph.mail", m_acc.id),
    ):
        saved = rpc.call(
            "routine.save",
            {
                "name": f"Watch {source}",
                "instruction": "Report changes.",
                "trigger": {"kind": "event", "source": source, "connection_id": cid},
                "enabled": True,
            },
        )
        assert saved["routine"]["enabled"] is True


def test_r3_dst_spring_forward_previous_run_and_starts_at_have_non_negative_gap(
    isolated_db: sqlite3.Connection,
) -> None:
    tz = "America/New_York"
    slot = datetime(2026, 3, 8, 3, 0, tzinfo=ZoneInfo(tz)).timestamp()
    prev = schedules._previous_run("*/5 * * * *", tz, slot)  # pyright: ignore[reportPrivateUsage] - tests DST gap
    assert prev < slot
    assert datetime.fromtimestamp(prev, ZoneInfo(tz)).hour == 1

    routine = routines.save(
        isolated_db,
        routine_id="r-dst",
        name="Every 5 min",
        instruction="Check",
        schedule="*/5 * * * *",
        timezone=tz,
        enabled=True,
        next_at=slot,
        now=slot - 3600,
        timing=routines.Timing("flexible", 1, 0),
    )
    start = schedules.starts_at(routine)
    assert start is not None
    assert slot - 60 <= start <= slot


def test_r4_pause_and_resume_automated_event_routine_keeps_it_active(
    rpc: Rpc,
) -> None:
    with closing(db.connect()) as conn:
        acc = connections.save_connection(
            conn,
            provider="google",
            address="dana@acme.com",
            name="Dana",
            scopes=tuple(GOOGLE_SCOPES),
            now=NOW_TS,
        )
    saved = rpc.call(
        "routine.save",
        {
            "name": "Watch buyer mail",
            "instruction": "Alert on reply",
            "trigger": {"kind": "event", "source": "mail.changed", "connection_id": acc.id},
            "enabled": True,
        },
    )
    rid = saved["routine"]["id"]
    with closing(db.connect()) as conn:
        conn.execute(
            "INSERT INTO routine_automation(routine_id,subject,reason,goal,scope_json,match_key,"
            "explicit_timing,completion_condition,unbounded,state) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (rid, "Buyer", "Watch reply", "Follow buyer thread", "{}", "mk-1", 0, "", 0, "active"),
        )
        conn.commit()

    rpc.call("routine.set", {"routine_id": rid, "enabled": False})
    rpc.call("routine.set", {"routine_id": rid, "enabled": True})

    with closing(db.connect()) as conn:
        row = routines.find(conn, rid)
        auto = routine_automation.find(conn, rid)
    assert row is not None and bool(row.enabled) is True
    assert auto is not None and auto.state == "active"


def test_r5_stuck_one_off_stays_enabled_past_due_time(isolated_db: sqlite3.Connection) -> None:
    due = NOW_TS + 60.0
    saved = routines.save(
        isolated_db,
        routine_id="r-oneoff",
        name="One-off invoice",
        instruction="Send invoice",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=due,
        now=NOW_TS,
    )
    sessions.create_session(isolated_db, "sess-oneoff", source="job", model="gpt-5.4", now=NOW_TS)
    msg_id = sessions.add_message(
        isolated_db, "sess-oneoff", sessions.Message("user", "Send invoice"), now=NOW_TS
    )
    blocker_task = tasks.begin(
        isolated_db,
        session_id="sess-oneoff",
        message_id=msg_id,
        instruction="Send invoice",
        trigger="job",
        toolset="routine",
        owner="worker",
        now=NOW_TS,
    )
    routine_stuck.stick(
        isolated_db,
        saved.id,
        blocker_task.id,
        routine_stuck.Stuck("Needs customer email", "answer", None, "What is the customer email?"),
        NOW_TS + 10.0,
    )
    isolated_db.commit()

    scheduler.tick(cast(Any, None), isolated_db, due + 30.0)

    after = routines.find(isolated_db, saved.id)
    assert after is not None
    assert bool(after.enabled) is True
    assert after.next_at == due


def test_r6_unset_rep_timezone_does_not_pin_echoed_utc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    assert config.rep_timezone() is None
    result = routines_api.at_its_moment({"timezone": "UTC", "schedule": "0 9 * * *"})
    assert result["timezone"] is None
