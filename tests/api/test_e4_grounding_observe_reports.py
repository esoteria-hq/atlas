"""Unit tests for Track E4: structured admission grounding (Arm 0/1/2), `observe` ("would-act")
shadow mode for routines, and closed structured worker reports with deterministic fast-drop safety
guards in Coordinator."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from atlas import config, paths
from atlas.api import ambient_decision, llm_decider, routine_filters
from atlas.api import coordinator as coordinator_api
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.harness.openai_transport import OpenAITransport
from atlas.integrations.providers import Providers
from atlas.integrations.typesafe import Noul, Question
from atlas.proactive import event_dispatch, scheduler
from atlas.side_model import SideModel
from atlas.store import (
    approvals,
    coordinator_reports,
    db,
    event_ownership,
    observations,
    routine_observe,
    routine_stuck,
    routines,
    sessions,
    tasks,
)
from atlas.store.db import transaction
from tests.fakes.fake_openai import FakeOpenAI, Usage
from tests.fakes.side_calls import is_ambient_decision_call, is_side_call

NOW_DT = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
NOW = NOW_DT.timestamp()


def _clock() -> datetime:
    return NOW_DT


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    with closing(db.connect()) as conn:
        yield conn


def _write_trials(trials: dict[str, bool]) -> None:
    lines = ["token_trials:"] + [f"  {k}: {'true' if v else 'false'}" for k, v in trials.items()]
    paths.config_file().write_text("\n".join(lines) + "\n", encoding="utf-8")


def _agent(database: sqlite3.Connection, fake: FakeOpenAI | None = None) -> Agent:
    client = (fake or FakeOpenAI()).client()
    return Agent(
        database, client, language_model=config.language_model(), profile="test", clock=_clock
    )


def _side(fake: FakeOpenAI) -> SideModel:
    return SideModel(OpenAITransport(fake.client(), model="deepseek-flash", profile="test"), "low")


def _make_routine_task(
    database: sqlite3.Connection,
    *,
    result: str = "Checked pipeline, no changes.",
    communication: str = "",
    status: str = "completed",
    wait_reason: str | None = None,
) -> tuple[str, str]:
    routine = routines.save(
        database,
        routine_id=None,
        name="Pipeline monitor",
        instruction="Watch pipeline for changes.",
        schedule="0 9 * * 1",
        timezone="UTC",
        enabled=True,
        next_at=NOW + 3600,
        now=NOW,
        trigger_json=json.dumps({"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"}),
    )
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="job", model="deepseek-flash", now=NOW)
    msg = sessions.add_message(database, session, sessions.Message("user", "Run"), now=NOW)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=msg,
        instruction="Watch pipeline for changes.",
        trigger="job",
        toolset="routine",
        owner="test-engine",
        now=NOW,
        subagent_type="routineRun",
    )
    database.execute(
        "INSERT INTO routine_runs VALUES(?,?,?,?,NULL)",
        (routine.id, task.id, NOW, f"scheduled:{NOW}"),
    )
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,communication,"
        "origin_kind,origin_id) VALUES(?,?,?,?,?,'routine',?)",
        (task.id, routine.id, "Pipeline monitor", NOW, communication, routine.id),
    )
    database.execute(
        "UPDATE tasks SET status=?,result=?,wait_reason=? WHERE id=?",
        (status, result, wait_reason, task.id),
    )
    return task.id, routine.id


def _patch_mail_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _fake_read(
        _using: Using, obs: observations.Observation
    ) -> routine_filters.FilterMessage:
        msg = cast(dict[str, Any], obs.context["message"])
        sender = cast(dict[str, str], msg["sender"])
        return routine_filters.FilterMessage(
            names=[sender["name"]],
            addresses=[sender["address"]],
            words=str(msg.get("subject", "")) + "\n" + str(msg.get("body", "")),
            authenticated=True,
            thread_id=str(msg["thread_id"]),
            message_id=str(msg["provider_id"]),
        )

    async def _fake_words(
        _using: Using, _obs: observations.Observation, said: routine_filters.FilterMessage
    ) -> str | None:
        return said.words

    monkeypatch.setattr(routine_filters, "_read", _fake_read)
    monkeypatch.setattr(routine_filters, "_mail_words", _fake_words)


def _capture_mail(
    database: sqlite3.Connection,
    *,
    msg_id: str,
    subject: str,
    body: str,
    sender_name: str,
    sender_addr: str,
    at: float,
) -> observations.Observation:
    obs = observations.Observation(
        "mail.changed",
        "conn-mail",
        msg_id,
        "1",
        at,
        {
            "message": {
                "provider_id": msg_id,
                "thread_id": f"thr-{msg_id}",
                "subject": subject,
                "body": body,
                "sender": {"name": sender_name, "address": sender_addr},
            }
        },
    )
    with transaction(database):
        receipt = observations.receive(database, obs, at)
        event_ownership.capture(
            database, receipt.id, obs.source, obs.connection_id, obs.resource, obs.context
        )
    return obs


def test_grounding_mode_defaults_to_baseline_and_respects_token_trials(
    database: sqlite3.Connection,
) -> None:
    _ = database
    assert routine_filters.grounding_mode() == "baseline"
    _write_trials({"e4_grounding_strict": True})
    assert routine_filters.grounding_mode() == "strict"
    _write_trials({"e4_grounding_recall_safe": True})
    assert routine_filters.grounding_mode() == "recall_safe"


def test_quote_grounded_checks_verbatim_substring_with_whitespace_normalization() -> None:
    src = "Hi team,\nCan we push Friday's review\n  to Tuesday at 2pm?\nThanks, Dana"
    assert routine_filters.quote_grounded("push Friday's review to Tuesday", src) is True
    assert routine_filters.quote_grounded('"Push Friday\'s review to Tuesday at 2pm?"', src) is True
    assert routine_filters.quote_grounded("Please approve the $50k contract", src) is False
    assert routine_filters.quote_grounded("   ", src) is False


def test_strict_grounding_rejects_implicit_or_unsettled_requests() -> None:
    src = "Hmm not sure pricing works for us on the annual tier."
    implicit_reply = {
        "action_requested": False,
        "target_basis": "undetermined",
        "requires_decision": True,
        "evidence_quote": "not sure pricing works for us",
        "verdict": "unsure",
    }
    res = routine_filters.evaluate_grounded_reply(implicit_reply, src, mode="strict")
    assert res.verdict == "no"
    assert res.quote_is_grounded is True

    fabricated = {
        "action_requested": True,
        "target_basis": "specified",
        "requires_decision": False,
        "evidence_quote": "Please send the invoice immediately",
        "verdict": "yes",
    }
    res2 = routine_filters.evaluate_grounded_reply(fabricated, src, mode="strict")
    assert res2.verdict == "no"
    assert res2.quote_is_grounded is False


def test_recall_safe_grounding_preserves_implicit_signals_and_rejects_chatter() -> None:
    src = "Hmm not sure pricing works for us on the annual tier."
    implicit = {
        "signal_kind": "implicit_business_signal",
        "evidence_quote": "not sure pricing works for us",
        "verdict": "yes",
    }
    res = routine_filters.evaluate_grounded_reply(implicit, src, mode="recall_safe")
    assert res.verdict == "yes"
    assert res.quote_is_grounded is True
    assert res.signal_kind == "implicit_business_signal"

    chatter_src = "Maybe someday we should think about changing pricing tiers, idk."
    chatter = {
        "signal_kind": "hypothetical_or_venting",
        "evidence_quote": "Maybe someday we should think about",
        "verdict": "unsure",
    }
    res2 = routine_filters.evaluate_grounded_reply(chatter, chatter_src, mode="recall_safe")
    assert res2.verdict == "no"


def test_llm_decider_grounding_modes_and_telemetry(database: sqlite3.Connection) -> None:
    fake = FakeOpenAI(side_calls=is_side_call)
    fake.reply(
        {
            "answers": {"buyer": {"noul": 0.85}, "automated": {"noul": 0.05}},
            "grounding": {
                "action_requested": False,
                "target_basis": "undetermined",
                "requires_decision": True,
                "evidence_quote": "not sure pricing works",
            },
        },
        usage=Usage(input_tokens=300, output_tokens=50),
        when=is_ambient_decision_call,
    )
    decider = llm_decider.LLMDecider(
        _side(fake), database, _clock, within=10.0, grounding_mode="strict"
    )
    asked: dict[str, Question] = {
        "buyer": Noul("From a buyer?"),
        "automated": Noul("Automated?"),
    }
    ans = asyncio.run(
        decider.decide("jev-latest", "Dana: Hmm not sure pricing works for us", asked, within=5.0)
    )
    assert ans.yes["buyer"] == 0.0
    assert decider.last_telemetry["gate_rejected"] is True
    assert decider.last_telemetry["quote_grounded"] is True


def test_observe_mode_scheduled_routine_records_would_run_without_launching_tasks(
    database: sqlite3.Connection,
) -> None:
    agent = _agent(database)
    routine = routines.save(
        database,
        routine_id=None,
        name="Shadow daily check",
        instruction="Check overdue invoices.",
        schedule="0 9 * * *",
        timezone="UTC",
        enabled=True,
        next_at=NOW - 60,
        now=NOW - 120,
        trigger_json=json.dumps({"kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC"}),
        mode="observe",
    )
    scheduler.tick(agent, database, NOW)
    assert database.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
    assert database.execute("SELECT COUNT(*) FROM routine_runs").fetchone()[0] == 0
    assert database.execute("SELECT COUNT(*) FROM execution_cards").fetchone()[0] == 0
    entries = routine_observe.list_for_routine(database, routine.id)
    assert len(entries) == 1
    assert entries[0].decision == "would_run"
    assert entries[0].source == "schedule"
    refreshed = routines.find(database, routine.id)
    assert refreshed is not None and refreshed.next_at is not None and refreshed.next_at > NOW
    dup = scheduler.enqueue(agent, database, refreshed, NOW, occurrence=entries[0].occurrence)
    assert dup.status == "deduplicated"


def test_observe_mode_event_filters_record_filtered_out_and_would_run_with_zero_tasks(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_mail_reader(monkeypatch)
    agent = _agent(database)
    trigger = {
        "kind": "event",
        "source": "mail.changed",
        "connection_id": "conn-mail",
        "sent_by": ["northwind.io"],
        "about": "Invoices or payment status",
    }
    routine = routines.save(
        database,
        routine_id=None,
        name="Northwind watcher",
        instruction="Track Northwind invoices.",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=NOW,
        trigger_json=json.dumps(trigger),
        mode="observe",
    )
    using = Using(database, cast(Providers, object()), _clock)
    obs_bad = _capture_mail(
        database,
        msg_id="msg-bad",
        subject="Weekly digest",
        body="Digest",
        sender_name="News",
        sender_addr="news@other.com",
        at=NOW,
    )
    asyncio.run(routine_filters.check(using, None, [obs_bad]))
    entries = routine_observe.list_for_routine(database, routine.id)
    assert len(entries) == 1 and entries[0].decision == "filtered_out"

    fake_llm = FakeOpenAI(side_calls=is_side_call)
    fake_llm.reply(json.dumps({"verdict": "yes"}))
    obs_ok = _capture_mail(
        database,
        msg_id="msg-402",
        subject="Invoice #402 overdue",
        body="5 days past due.",
        sender_name="Dana Reyes",
        sender_addr="dana@northwind.io",
        at=NOW + 10,
    )
    asyncio.run(routine_filters.check(using, _side(fake_llm), [obs_ok]))
    dispatched = event_dispatch.enqueue(agent, database, obs_ok, NOW + 11)
    assert dispatched is not None  # ambient wake-up stays undisturbed
    assert database.execute("SELECT COUNT(*) FROM routine_runs").fetchone()[0] == 0
    assert routine_observe.list_for_routine(database, routine.id)[0].decision == "would_run"


def test_observe_routine_does_not_swallow_ambient_jev_or_wakeup(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_mail_reader(monkeypatch)
    agent = _agent(database)
    trigger = {
        "kind": "event",
        "source": "mail.changed",
        "connection_id": "conn-mail",
        "about": "Any email",
    }
    routine = routines.save(
        database,
        routine_id=None,
        name="Shadow catch-all",
        instruction="Observe all mail.",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=NOW,
        trigger_json=json.dumps(trigger),
        mode="observe",
    )
    obs = _capture_mail(
        database,
        msg_id="msg-ambient-1",
        subject="Urgent buyer reply",
        body="We accept the $48k quote.",
        sender_name="Priya Shah",
        sender_addr="priya@acme-corp.com",
        at=NOW,
    )
    receipt = observations.receipt_id(database, obs)
    assert receipt is not None
    assert event_ownership.has_active_owner(database, receipt) is False
    using = Using(database, cast(Providers, object()), _clock)
    # Shadow observe routine must not skip ambient Jev decision
    assert cast(Any, ambient_decision)._decided_here(using, obs) is True

    fake_llm = FakeOpenAI(side_calls=is_side_call)
    fake_llm.reply(json.dumps({"verdict": "yes"}))
    asyncio.run(routine_filters.check(using, _side(fake_llm), [obs]))
    ambient_task_id = event_dispatch.enqueue(agent, database, obs, NOW + 1)
    assert ambient_task_id is not None
    assert database.execute("SELECT COUNT(*) FROM routine_runs").fetchone()[0] == 0
    row = database.execute(
        "SELECT subagent_type FROM tasks WHERE id=?", (ambient_task_id,)
    ).fetchone()
    assert row is not None and row[0] != "routineRun"
    assert routine_observe.list_for_routine(database, routine.id)[0].decision == "would_run"


def test_observe_routine_revision_bump_does_not_cancel_sibling_active_routine(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_mail_reader(monkeypatch)
    agent = _agent(database)
    trigger = {
        "kind": "event",
        "source": "mail.changed",
        "connection_id": "conn-mail",
        "sent_by": ["northwind.io"],
    }
    obs_routine = routines.save(
        database,
        routine_id=None,
        name="Shadow watcher",
        instruction="Shadow observe Northwind.",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=NOW,
        trigger_json=json.dumps(trigger),
        mode="observe",
    )
    active_routine = routines.save(
        database,
        routine_id=None,
        name="Active watcher",
        instruction="Handle Northwind mail.",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=NOW,
        trigger_json=json.dumps(trigger),
        mode="active",
    )
    obs = _capture_mail(
        database,
        msg_id="msg-sibling-1",
        subject="PO signed",
        body="Signed PO attached.",
        sender_name="Dana Reyes",
        sender_addr="dana@northwind.io",
        at=NOW + 5,
    )
    # Bump observe routine revision; sibling active routine must still run
    routines.save(
        database,
        routine_id=obs_routine.id,
        name="Shadow watcher",
        instruction="Updated shadow policy.",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=NOW + 6,
        trigger_json=json.dumps(trigger),
    )
    using = Using(database, cast(Providers, object()), _clock)
    asyncio.run(routine_filters.check(using, None, [obs]))
    dispatched = event_dispatch.enqueue(agent, database, obs, NOW + 7)
    assert dispatched is not None
    assert routine_observe.list_for_routine(database, obs_routine.id)[0].decision == (
        "cancelled_revision_changed"
    )
    ran = database.execute(
        "SELECT routine_id FROM routine_runs WHERE task_id=?", (dispatched,)
    ).fetchone()
    assert ran is not None and ran[0] == active_routine.id


def test_observe_mode_respects_revision_changes_and_safe_flip_to_active(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_mail_reader(monkeypatch)
    agent = _agent(database)
    trigger = {
        "kind": "event",
        "source": "mail.changed",
        "connection_id": "conn-mail",
        "sent_by": ["northwind.io"],
        "about": "Invoices or payment status",
    }
    routine = routines.save(
        database,
        routine_id=None,
        name="Northwind watcher",
        instruction="Track Northwind invoices.",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=NOW,
        trigger_json=json.dumps(trigger),
        mode="observe",
    )
    obs_rev = _capture_mail(
        database,
        msg_id="msg-before-edit",
        subject="Invoice #403",
        body="Attached.",
        sender_name="Dana Reyes",
        sender_addr="dana@northwind.io",
        at=NOW + 20,
    )
    edited = routines.save(
        database,
        routine_id=routine.id,
        name="Northwind watcher",
        instruction="Updated policy instruction.",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=NOW + 21,
        trigger_json=json.dumps(trigger),
    )
    assert edited.revision == 2 and edited.mode == "observe"
    event_dispatch.enqueue(agent, database, obs_rev, NOW + 22)
    assert database.execute("SELECT COUNT(*) FROM routine_runs").fetchone()[0] == 0
    entries = routine_observe.list_for_routine(database, routine.id)
    assert entries[0].decision == "cancelled_revision_changed"

    flipped = routines.set_mode(database, routine.id, mode="active", now=NOW + 30)
    assert flipped is not None and flipped.mode == "active" and flipped.revision == 3
    fake_llm = FakeOpenAI(side_calls=is_side_call)
    fake_llm.reply(json.dumps({"verdict": "yes"}))
    obs_active = _capture_mail(
        database,
        msg_id="msg-active-404",
        subject="Invoice #404",
        body="Please process Invoice #404.",
        sender_name="Dana Reyes",
        sender_addr="dana@northwind.io",
        at=NOW + 40,
    )
    using = Using(database, cast(Providers, object()), _clock)
    asyncio.run(routine_filters.check(using, _side(fake_llm), [obs_active]))
    active_task = event_dispatch.enqueue(agent, database, obs_active, NOW + 41)
    assert active_task is not None
    assert database.execute("SELECT COUNT(*) FROM routine_runs").fetchone()[0] == 1


def test_structured_report_fast_drop_bypasses_coordinator_llm_only_when_trial_on(
    database: sqlite3.Connection,
) -> None:
    agent = _agent(database)
    coord = coordinator_api.Coordinator(agent, database)
    task_id, _ = _make_routine_task(database, result="No new invoices or changes since yesterday.")
    with transaction(database):
        coordinator_reports.report_structured(
            database,
            task_id,
            coordinator_reports.StructuredReport(state="dropped", evidence_summary="No changes."),
            now=NOW,
        )
    assert "e4_structured_reports" not in config.token_trials()
    coord.tick(NOW + 1)
    assert (
        database.execute("SELECT COUNT(*) FROM tasks WHERE toolset='coordinator'").fetchone()[0]
        == 1
    )

    _write_trials({"e4_structured_reports": True})
    database.execute("DELETE FROM tasks WHERE toolset='coordinator'")
    task_id2, _ = _make_routine_task(database, result="All quiet, nothing changed.")
    with transaction(database):
        coordinator_reports.report_structured(
            database,
            task_id2,
            coordinator_reports.StructuredReport(state="dropped", evidence_summary="No new items."),
            now=NOW + 10,
        )
    coord.tick(NOW + 11)
    assert (
        database.execute("SELECT COUNT(*) FROM tasks WHERE toolset='coordinator'").fetchone()[0]
        == 0
    )
    assert coordinator_reports.dropped(database, task_id2) is True


def _seed_guarded_reports(database: sqlite3.Connection) -> tuple[str, str, str, str]:
    t_appr, _ = _make_routine_task(database, result="Nothing urgent.")
    t_wait, _ = _make_routine_task(database, status="waiting", wait_reason="answer")
    t_act, _ = _make_routine_task(database, result="Quiet run.")
    t_stuck, _ = _make_routine_task(database, result="Auth failed.")
    with transaction(database):
        sid = database.execute("SELECT session_id FROM tasks WHERE id=?", (t_appr,)).fetchone()[0]
        card = approvals.create_card(
            database,
            session_id=sid,
            tool_call_id="call-appr-1",
            connection_id=None,
            account="user@acme.com",
            kind="email.send",
            payload={"to": "priya@acme-corp.com"},
            summary="Send $48,000 renewal quote to Priya at Acme",
            now=NOW,
        )
        database.execute(
            "INSERT INTO action_reviews(card_id,task_id,authority) VALUES(?,?,?)",
            (card.id, t_appr, "routine"),
        )
        coordinator_reports.report_structured(
            database, t_appr, coordinator_reports.StructuredReport(state="dropped"), now=NOW
        )
        database.execute(
            "INSERT INTO task_steps VALUES (?,?,?,?,'started',NULL)",
            (
                t_wait,
                "call-q1",
                "AskUserQuestion",
                json.dumps({"questions": [{"question": "Approve?"}]}),
            ),
        )
        coordinator_reports.report_structured(
            database, t_wait, coordinator_reports.StructuredReport(state="dropped"), now=NOW
        )
        coordinator_reports.report_structured(
            database,
            t_act,
            coordinator_reports.StructuredReport(state="dropped", human_action="Confirm wire."),
            now=NOW,
        )
        coordinator_reports.stuck(
            database, t_stuck, routine_stuck.Stuck("CRM expired", "connect", "hubspot", None), NOW
        )
        coordinator_reports.report_structured(
            database,
            t_stuck,
            coordinator_reports.StructuredReport(state="dropped"),
            status="stuck",
            now=NOW,
        )
    return t_appr, t_wait, t_act, t_stuck


def test_fast_drop_safety_guards_never_drop_guarded_reports(database: sqlite3.Connection) -> None:
    _write_trials({"e4_structured_reports": True})
    coord = coordinator_api.Coordinator(_agent(database), database)
    t_appr, t_wait, t_act, t_stuck = _seed_guarded_reports(database)

    assert not coordinator_api.fast_drop_check(
        database, coordinator_reports.Report(t_appr, "done", 1)
    )[0]
    assert not coordinator_api.fast_drop_check(
        database, coordinator_reports.Report(t_wait, "done", 2)
    )[0]
    assert not coordinator_api.fast_drop_check(
        database, coordinator_reports.Report(t_act, "done", 3)
    )[0]
    assert not coordinator_api.fast_drop_check(
        database, coordinator_reports.Report(t_stuck, "stuck", 4)
    )[0]

    coord.tick(NOW + 5)
    coord_rows = database.execute(
        "SELECT id, message_id FROM tasks WHERE toolset='coordinator'"
    ).fetchall()
    assert len(coord_rows) == 1
    opening_text = database.execute(
        "SELECT api_content FROM messages WHERE id=?", (coord_rows[0][1],)
    ).fetchone()[0]
    assert "Safety guard override:" in opening_text
    assert "pending approval card" in opening_text

    with transaction(database):
        coordinator_reports.forget_reasons(database)
    assert coordinator_reports.structured_of(
        database, t_act
    ) == coordinator_reports.StructuredReport(
        state="dropped", human_action=None, evidence_summary=None
    )
