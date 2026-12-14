"""Phase 1 operational invariants: human-wake priority slots & ordering, and unread joined
observation release on pre-run task stop/fail/crash."""

import json
import sqlite3
import time
import uuid
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import pytest

from atlas import host_load, paths
from atlas.api import chat_wakes
from atlas.api.task_recovery import is_held
from atlas.config import Efforts, LanguageModelConfig
from atlas.harness import run_admission
from atlas.harness.agent import Agent
from atlas.proactive import event_dispatch, events
from atlas.store import (
    connections,
    observations,
    routines,
    runs,
    sessions,
    task_counts,
    task_directions,
    tasks,
)
from atlas.store.db import connect
from atlas.store.observations import Observation
from tests.fakes.fake_openai import FakeOpenAI

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC).timestamp()

type WakeKind = Literal[
    "chat",
    "compose",
    "chat_approval_wake",
    "watched_item_reply",
    "card_approval_click",
    "user_direction_continue",
]
type FaultKind = Literal[
    "stop_before_claim",
    "fence_before_claim",
    "stop_during_prepare",
    "fail_before_claim",
    "fail_during_prepare",
    "finish_failed_before_run",
    "finish_stopped_before_run",
]
type EndingKind = Literal[
    "fail_after_run",
    "stop_after_run",
    "finish_failed_after_run",
    "completed_with_run",
    "completed_without_run",
]
WAKE_KINDS: tuple[WakeKind, ...] = (
    "chat",
    "compose",
    "chat_approval_wake",
    "watched_item_reply",
    "card_approval_click",
    "user_direction_continue",
)
FAULTS: tuple[FaultKind, ...] = (
    "stop_before_claim",
    "fence_before_claim",
    "stop_during_prepare",
    "fail_before_claim",
    "fail_during_prepare",
    "finish_failed_before_run",
    "finish_stopped_before_run",
)
ENDINGS: tuple[EndingKind, ...] = (
    "fail_after_run",
    "stop_after_run",
    "finish_failed_after_run",
    "completed_with_run",
    "completed_without_run",
)


def _make_agent(database: sqlite3.Connection, fake_openai: FakeOpenAI) -> Agent:
    effort = Efforts(
        run="high",
        compression_summary="high",
        memory_upkeep="high",
        title="none",
        rolodex="low",
        vision="medium",
    )
    return Agent(
        database,
        fake_openai.client(),
        language_model=LanguageModelConfig(
            model="gpt-6-luna", effort=effort, compress_at_tokens=250_000
        ),
        profile="dana",
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
    )


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


@pytest.fixture
def agent(database: sqlite3.Connection, fake_openai: FakeOpenAI) -> Agent:
    return _make_agent(database, fake_openai)


def _write_policy(active_tasks: int, *, active_children: int = 4, queued_tasks: int = 200) -> None:
    paths.config_file().write_text(
        f"execution:\n  active_tasks: {active_tasks}\n"
        f"  active_children: {active_children}\n"
        f"  queued_tasks: {queued_tasks}\n"
    )


def _seed_task(
    database: sqlite3.Connection,
    agent: Agent,
    session_id: str,
    *,
    trigger: Literal["chat", "compose", "job", "event", "round"] = "job",
    status: Literal["ready", "running"] = "ready",
    now: float = NOW,
    created_at: float | None = None,
    parent_id: str | None = None,
) -> tasks.Task:
    toolset = "chat" if trigger in ("chat", "compose") else "proactive"
    if parent_id is None:
        agent.admit(session_id, f"Work {session_id}", trigger=trigger, toolset=toolset)
        task = tasks.current(database, session_id)
        assert task is not None
    else:
        if sessions.find_session(database, session_id) is None:
            sessions.create_session(
                database, session_id, source=trigger, model="gpt-6-luna", now=now
            )
        msg_id = sessions.add_message(
            database, session_id, sessions.Message("user", f"Child {session_id}"), now=now
        )
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=msg_id,
            instruction=f"Child {session_id}",
            trigger=trigger,
            toolset="child",
            owner="engine",
            now=now,
            parent_id=parent_id,
            subagent_type="executor",
        )
    ts = now if created_at is None else created_at
    if status == "running":
        database.execute(
            "UPDATE tasks SET status='running',owner='engine',lease_until=?,created_at=? "
            "WHERE id=?",
            (now + 3600, ts, task.id),
        )
    else:
        database.execute(
            "UPDATE tasks SET status='ready',owner=NULL,lease_until=0,created_at=? WHERE id=?",
            (ts, task.id),
        )
    if created_at is not None:
        database.execute("UPDATE task_authority SET created_at=? WHERE task_id=?", (ts, task.id))
    database.commit()
    found = tasks.find(database, task.id)
    assert found is not None
    return found


def _seed_human_wake(
    database: sqlite3.Connection, agent: Agent, kind: WakeKind, suffix: str, *, now: float = NOW
) -> tasks.Task:
    if kind in ("chat", "compose"):
        return _seed_task(database, agent, f"{kind}-{suffix}", trigger=kind, now=now)
    if kind == "chat_approval_wake":
        sid = f"chat-wake-{suffix}"
        first = _seed_task(database, agent, sid, trigger="chat", now=now - 10)
        claimed = tasks.claim(database, first.id, "engine", now=now - 9)
        assert claimed is not None
        tasks.finish(database, claimed, "completed", now=now - 8)
        return chat_wakes.own_turn(agent, database, sid, "Sent.", now=now)
    trigger: Literal["event", "job"] = "job" if kind == "user_direction_continue" else "event"
    task = _seed_task(database, agent, f"{kind}-{suffix}", trigger=trigger, created_at=now - 10)
    if kind == "watched_item_reply":
        database.execute(
            "INSERT INTO execution_answers(task_id,question_id,questions_json,answer,answered_at) "
            "VALUES(?,?,?,?,?)",
            (task.id, f"q-{suffix}", "[]", "Yes, go ahead.", now),
        )
        task_directions.add_authority(database, task.id, "Yes, go ahead.", now=now)
    elif kind == "card_approval_click":
        card_id = f"card-{suffix}-{uuid.uuid4().hex[:8]}"
        database.execute(
            "INSERT INTO approvals(id,session_id,tool_call_id,account,kind,summary,payload,status,"
            "created_at,decided_at,decided_by) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                card_id,
                task.session_id,
                f"call-{suffix}",
                "dana@example.com",
                "email.send",
                "Send follow-up",
                "{}",
                "sent",
                now - 5,
                now,
                "pressed",
            ),
        )
        database.execute(
            "INSERT INTO action_reviews(card_id,task_id,authority) VALUES(?,?,?)",
            (card_id, task.id, "[]"),
        )
    else:
        task_directions.add_authority(database, task.id, "Keep going.", now=now)
    database.commit()
    found = tasks.find(database, task.id)
    assert found is not None
    return found


def _seed_connection(database: sqlite3.Connection) -> str:
    existing = connections.list_connections(database)
    if existing:
        return existing[0].id
    saved = connections.save_connection(
        database,
        provider="google",
        address="dana@example.com",
        name="Dana",
        scopes=("mail",),
        now=NOW - 100,
    )
    return saved.id


def _make_observation(
    *,
    connection_id: str,
    thread_id: str,
    version: str,
    subject: str = "Deal update",
    occurred_at: float = NOW,
) -> Observation:
    return Observation(
        source="mail.changed",
        connection_id=connection_id,
        resource=f"msg-{version}",
        version=version,
        occurred_at=occurred_at,
        context={
            "message": {
                "thread_id": thread_id,
                "subject": subject,
                "sender": {"address": "dana@globex.com", "name": "Dana"},
            }
        },
        origin="event",
    )


def _seed_event_routine(
    database: sqlite3.Connection, connection_id: str, routine_id: str
) -> routines.Routine:
    trigger_json = json.dumps(
        {
            "kind": "event",
            "source": "mail.changed",
            "connection_id": connection_id,
            "resource": "*",
            "event_kinds": [],
        }
    )
    return routines.save(
        database,
        routine_id=routine_id,
        name="Mail watcher",
        instruction="Handle deal mail.",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=NOW - 100,
        trigger_json=trigger_json,
    )


def _record_started_run(database: sqlite3.Connection, task: tasks.Task, now: float = NOW) -> None:
    runs.begin(
        database,
        session_id=task.session_id,
        task_id=task.id,
        trigger=task.trigger,
        toolset=task.toolset,
        surface="proactive",
        prompt_version=None,
        model="gpt-6-luna",
        now=now,
    )


def _simulate_recovery_pass(database: sqlite3.Connection, agent: Agent, *, now: float) -> list[str]:
    claimed_ids: list[str] = []
    for task in tasks.ready(database, now=now):
        if is_held(agent, database, task, now):
            continue
        claimed = tasks.claim(database, task.id, agent.owner, now=now)
        if claimed is not None:
            claimed_ids.append(claimed.id)
    return claimed_ids


@pytest.mark.parametrize("active_tasks", [8, 16, 32])
@pytest.mark.parametrize("wake_kind", WAKE_KINDS)
def test_human_wakes_never_starve_under_saturated_background_pool(
    database: sqlite3.Connection,
    agent: Agent,
    monkeypatch: pytest.MonkeyPatch,
    active_tasks: int,
    wake_kind: WakeKind,
) -> None:
    _write_policy(active_tasks)
    monkeypatch.setattr(host_load, "current_pressure", lambda: "normal")
    monkeypatch.setattr(host_load, "HUMAN_WAKE_PRIORITY_ENABLED", True)

    bg_slots = host_load.background_slots(active_tasks, pressure="normal")
    for idx in range(bg_slots):
        _seed_task(database, agent, f"run-bg-{idx}", trigger="job", status="running")
    for idx in range(active_tasks):
        _seed_task(database, agent, f"aged-bg-{idx}", trigger="event", created_at=NOW - 600 - idx)
    human = _seed_human_wake(database, agent, wake_kind, f"{active_tasks}-{wake_kind}")

    assert tasks.ready(database, now=NOW)[0].id == human.id
    assert is_held(agent, database, human, NOW) is False
    assert _simulate_recovery_pass(database, agent, now=NOW) == [human.id]


@pytest.mark.parametrize("active_tasks", [4, 8, 16, 32])
@pytest.mark.parametrize("pressure", ["normal", "elevated", "high"])
def test_background_subagents_cannot_consume_reserved_interactive_slots(
    database: sqlite3.Connection,
    agent: Agent,
    monkeypatch: pytest.MonkeyPatch,
    active_tasks: int,
    pressure: host_load.Pressure,
) -> None:
    _write_policy(active_tasks, active_children=8)
    monkeypatch.setattr(host_load, "current_pressure", lambda: pressure)
    monkeypatch.setattr(host_load, "HUMAN_WAKE_PRIORITY_ENABLED", True)

    bg_slots = host_load.background_slots(active_tasks, pressure=pressure)
    parents = [
        _seed_task(database, agent, f"bg-parent-{i}", trigger="job", status="running")
        for i in range(bg_slots)
    ]
    bg_children = [
        _seed_task(
            database,
            agent,
            f"bg-child-{i}",
            trigger="job",
            status="ready",
            parent_id=parents[i % len(parents)].id,
        )
        for i in range(3)
    ]
    human = _seed_human_wake(database, agent, "chat", f"sub-{active_tasks}-{pressure}")

    assert all(is_held(agent, database, child, NOW) is True for child in bg_children)
    assert is_held(agent, database, human, NOW) is False
    assert _simulate_recovery_pass(database, agent, now=NOW) == [human.id]


@pytest.mark.parametrize("active_tasks", [4, 8, 16, 32])
def test_chat_subagents_still_run_when_background_quota_is_full(
    database: sqlite3.Connection,
    agent: Agent,
    monkeypatch: pytest.MonkeyPatch,
    active_tasks: int,
) -> None:
    _write_policy(active_tasks, active_children=4)
    monkeypatch.setattr(host_load, "current_pressure", lambda: "normal")
    monkeypatch.setattr(host_load, "HUMAN_WAKE_PRIORITY_ENABLED", True)

    for idx in range(host_load.background_slots(active_tasks, pressure="normal")):
        _seed_task(database, agent, f"bg-{idx}", trigger="job", status="running")
    chat_parent = _seed_task(database, agent, "chat-parent", trigger="chat", status="running")
    chat_child = _seed_task(
        database, agent, "chat-child", trigger="job", status="ready", parent_id=chat_parent.id
    )
    assert is_held(agent, database, chat_child, NOW) is False


@pytest.mark.parametrize("active_tasks", [2, 4, 8, 16, 32])
@pytest.mark.parametrize("wake_kind", ["chat", "watched_item_reply", "card_approval_click"])
def test_bounded_plus_one_burst_admits_exactly_one_human_wake_when_all_slots_are_background(
    database: sqlite3.Connection,
    agent: Agent,
    monkeypatch: pytest.MonkeyPatch,
    active_tasks: int,
    wake_kind: Literal["chat", "watched_item_reply", "card_approval_click"],
) -> None:
    _write_policy(active_tasks)
    monkeypatch.setattr(host_load, "current_pressure", lambda: "normal")
    monkeypatch.setattr(host_load, "HUMAN_WAKE_PRIORITY_ENABLED", True)

    for idx in range(active_tasks):
        _seed_task(database, agent, f"full-bg-{idx}", trigger="job", status="running")
    first_human = _seed_human_wake(database, agent, wake_kind, f"h1-{active_tasks}")
    second_human = _seed_human_wake(database, agent, wake_kind, f"h2-{active_tasks}")
    extra_bg = _seed_task(database, agent, "extra-bg", trigger="event", status="ready")

    assert is_held(agent, database, extra_bg, NOW) is True
    assert is_held(agent, database, first_human, NOW) is False
    assert run_admission.not_started(database, first_human, now=NOW, resumed=False) is None

    assert _simulate_recovery_pass(database, agent, now=NOW) == [first_human.id]
    assert task_counts.running(database, now=NOW) == active_tasks + 1
    assert is_held(agent, database, second_human, NOW) is True
    assert run_admission.not_started(database, second_human, now=NOW, resumed=False) == "queued"
    assert is_held(agent, database, extra_bg, NOW) is True


def test_burst_never_breaks_single_slot_serial_contract(
    database: sqlite3.Connection, agent: Agent, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_policy(1)
    monkeypatch.setattr(host_load, "current_pressure", lambda: "normal")
    monkeypatch.setattr(host_load, "HUMAN_WAKE_PRIORITY_ENABLED", True)

    _seed_task(database, agent, "single-bg", trigger="job", status="running")
    human = _seed_human_wake(database, agent, "chat", "single")
    assert is_held(agent, database, human, NOW) is True
    assert run_admission.not_started(database, human, now=NOW, resumed=False) == "queued"


@pytest.mark.parametrize("backlog_size", [8, 16, 32])
def test_three_tier_queue_ordering_places_human_before_aged_bg_before_fresh_bg(
    database: sqlite3.Connection,
    agent: Agent,
    monkeypatch: pytest.MonkeyPatch,
    backlog_size: int,
) -> None:
    monkeypatch.setattr(host_load, "HUMAN_WAKE_PRIORITY_ENABLED", True)
    aged_ids = [
        _seed_task(database, agent, f"aged-{i}", trigger="job", created_at=NOW - 1000 + i).id
        for i in range(backlog_size // 2)
    ]
    fresh_ids = [
        _seed_task(database, agent, f"fresh-{i}", trigger="event", created_at=NOW - 50 + i).id
        for i in range(backlog_size // 2)
    ]
    human_ids = [
        _seed_human_wake(database, agent, "chat", f"q1-{backlog_size}").id,
        _seed_human_wake(database, agent, "watched_item_reply", f"q2-{backlog_size}").id,
        _seed_human_wake(database, agent, "card_approval_click", f"q3-{backlog_size}").id,
    ]

    ordered = [t.id for t in tasks.ready(database, now=NOW)]
    assert set(ordered[:3]) == set(human_ids)
    assert ordered[3 : 3 + len(aged_ids)] == aged_ids
    assert ordered[3 + len(aged_ids) :] == fresh_ids


@pytest.mark.parametrize("pressure", ["elevated", "high"])
@pytest.mark.parametrize("wake_kind", ["watched_item_reply", "card_approval_click", "chat"])
def test_human_replied_cards_bypass_host_pressure_throttling(
    database: sqlite3.Connection,
    agent: Agent,
    monkeypatch: pytest.MonkeyPatch,
    pressure: host_load.Pressure,
    wake_kind: Literal["watched_item_reply", "card_approval_click", "chat"],
) -> None:
    _write_policy(8)
    monkeypatch.setattr(host_load, "current_pressure", lambda: pressure)
    monkeypatch.setattr(host_load, "HUMAN_WAKE_PRIORITY_ENABLED", True)

    _seed_task(database, agent, "running-chat", trigger="chat", status="running")
    for idx in range(host_load.background_slots(8, pressure=pressure)):
        _seed_task(database, agent, f"running-bg-{idx}", trigger="job", status="running")
    waiting_bg = _seed_task(database, agent, "waiting-bg", trigger="event", status="ready")
    human = _seed_human_wake(database, agent, wake_kind, f"press-{pressure}-{wake_kind}")

    assert is_held(agent, database, waiting_bg, NOW) is True
    assert is_held(agent, database, human, NOW) is False


@pytest.mark.parametrize("active_tasks", [8, 16, 32])
def test_alternating_baseline_vs_fixed_eliminates_human_wake_starvation(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, active_tasks: int
) -> None:
    _write_policy(active_tasks, active_children=8, queued_tasks=200)
    monkeypatch.setattr(host_load, "current_pressure", lambda: "normal")

    def run_trial(*, enabled: bool, run_idx: int) -> tuple[int, float]:
        trial_dir = tmp_path / f"trial-{active_tasks}-{enabled}-{run_idx}"
        trial_dir.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv("ATLAS_HOME", str(trial_dir))
        _write_policy(active_tasks, active_children=8, queued_tasks=200)
        monkeypatch.setattr(host_load, "HUMAN_WAKE_PRIORITY_ENABLED", enabled)
        with closing(connect()) as db:
            trial_agent = _make_agent(db, fake_openai)
            bg_slots = host_load.background_slots(active_tasks, pressure="normal")
            parents = [
                _seed_task(db, trial_agent, f"bg-{i}", trigger="job", status="running")
                for i in range(bg_slots)
            ]
            for i in range(host_load.RESERVED_INTERACTIVE):
                _seed_task(
                    db,
                    trial_agent,
                    f"bg-sub-{i}",
                    trigger="job",
                    created_at=NOW - 500 - i,
                    parent_id=parents[i % len(parents)].id,
                )
            for i in range(active_tasks):
                _seed_task(
                    db, trial_agent, f"aged-bg-{i}", trigger="event", created_at=NOW - 600 - i
                )
            wakes = [
                _seed_human_wake(db, trial_agent, "chat", "c-1"),
                _seed_human_wake(db, trial_agent, "watched_item_reply", "w-1"),
            ]
            t0 = time.perf_counter()
            claimed = set(_simulate_recovery_pass(db, trial_agent, now=NOW))
            starved = sum(1 for w in wakes if w.id not in claimed)
            return starved, (time.perf_counter() - t0) * 1000

    baseline_starved: list[int] = []
    fixed_starved: list[int] = []
    for run_idx in range(5):
        s_base, _ = run_trial(enabled=False, run_idx=run_idx)
        s_fix, _ = run_trial(enabled=True, run_idx=run_idx)
        baseline_starved.append(s_base)
        fixed_starved.append(s_fix)

    assert all(s == 2 for s in baseline_starved)
    assert all(s == 0 for s in fixed_starved)


def _seed_joined(
    database: sqlite3.Connection,
    agent: Agent,
    *,
    path_kind: Literal["wake_up", "routine"],
    tag: str,
    joined_count: int,
) -> tuple[str, str, str, list[str]]:
    conn_id = _seed_connection(database)
    if path_kind == "routine":
        _seed_event_routine(database, conn_id, tag)
    enqueue_fn = events.enqueue if path_kind == "wake_up" else event_dispatch.enqueue
    origin_obs = _make_observation(
        connection_id=conn_id, thread_id=f"t-{tag}", version=f"{tag}-v0", subject="First"
    )
    task_id = enqueue_fn(agent, database, origin_obs, NOW)
    assert task_id is not None
    origin_id = observations.receipt_id(database, origin_obs)
    assert origin_id is not None
    joined_ids: list[str] = []
    for idx in range(1, joined_count + 1):
        obs = _make_observation(
            connection_id=conn_id,
            thread_id=f"t-{tag}",
            version=f"{tag}-v{idx}",
            subject=f"Follow-up {idx}",
            occurred_at=NOW + idx,
        )
        assert enqueue_fn(agent, database, obs, NOW + idx) == task_id
        rid = observations.receipt_id(database, obs)
        assert rid is not None
        joined_ids.append(rid)
    return conn_id, task_id, origin_id, joined_ids


def _inject_fault(database: sqlite3.Connection, task_id: str, fault: FaultKind) -> None:
    if fault == "stop_before_claim":
        tasks.stop(database, task_id, now=NOW + 20)
    elif fault == "fence_before_claim":
        tasks.fence(database, task_id, why="source vanished", now=NOW + 20, reason=None)
    elif fault == "fail_before_claim":
        tasks.fail(database, task_id, "could not start", now=NOW + 20)
    else:
        claimed = tasks.claim(database, task_id, "engine", now=NOW + 15)
        assert claimed is not None
        if fault == "stop_during_prepare":
            tasks.stop(database, claimed.id, now=NOW + 20)
        elif fault == "fail_during_prepare":
            tasks.fail(database, claimed.id, "prepare exploded", now=NOW + 20)
        elif fault == "finish_failed_before_run":
            tasks.finish(database, claimed, "failed", now=NOW + 20, result="preflight error")
        else:
            tasks.finish(database, claimed, "stopped", now=NOW + 20)


@pytest.mark.parametrize("path_kind", ["wake_up", "routine"])
@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("joined_count", [1, 3, 5, 10])
def test_unread_joined_observations_released_at_every_prerun_fault_point(
    database: sqlite3.Connection,
    agent: Agent,
    monkeypatch: pytest.MonkeyPatch,
    path_kind: Literal["wake_up", "routine"],
    fault: FaultKind,
    joined_count: int,
) -> None:
    monkeypatch.setattr(observations, "UNREAD_RELEASE_ENABLED", True)
    tag = f"{path_kind}-{fault}-{joined_count}"
    conn_id, task_id, origin_id, joined_ids = _seed_joined(
        database, agent, path_kind=path_kind, tag=tag, joined_count=joined_count
    )

    _inject_fault(database, task_id, fault)

    origin_row = database.execute(
        "SELECT stage, task_id, release_count FROM proactive_observations WHERE id=?", (origin_id,)
    ).fetchone()
    assert origin_row == ("admitted", task_id, 0)

    for rid in joined_ids:
        row = database.execute(
            "SELECT stage, admitted, task_id, release_count FROM proactive_observations WHERE id=?",
            (rid,),
        ).fetchone()
        assert row == ("pending", 0, None, 1)

    remaining = database.execute(
        "SELECT COUNT(*) FROM routine_run_changes WHERE task_id=?", (task_id,)
    ).fetchone()[0]
    assert remaining == 0
    assert len({obs.version for obs in observations.pending(database, [conn_id])}) == joined_count
    assert observations.release_unread(database, task_id) == []
    for rid in joined_ids:
        assert (
            database.execute(
                "SELECT release_count FROM proactive_observations WHERE id=?", (rid,)
            ).fetchone()[0]
            == 1
        )


@pytest.mark.parametrize("path_kind", ["wake_up", "routine"])
@pytest.mark.parametrize("ending", ENDINGS)
@pytest.mark.parametrize("joined_count", [1, 3])
def test_already_read_or_completed_tasks_never_re_release_joined_observations(
    database: sqlite3.Connection,
    agent: Agent,
    monkeypatch: pytest.MonkeyPatch,
    path_kind: Literal["wake_up", "routine"],
    ending: EndingKind,
    joined_count: int,
) -> None:
    monkeypatch.setattr(observations, "UNREAD_RELEASE_ENABLED", True)
    tag = f"norel-{path_kind}-{ending}-{joined_count}"
    conn_id, task_id, origin_id, joined_ids = _seed_joined(
        database, agent, path_kind=path_kind, tag=tag, joined_count=joined_count
    )

    claimed = tasks.claim(database, task_id, "engine", now=NOW + 15)
    assert claimed is not None
    if ending != "completed_without_run":
        _record_started_run(database, claimed, now=NOW + 16)

    if ending == "fail_after_run":
        tasks.fail(database, claimed.id, "mid-run error", now=NOW + 20)
    elif ending == "stop_after_run":
        tasks.stop(database, claimed.id, now=NOW + 20)
    elif ending == "finish_failed_after_run":
        tasks.finish(database, claimed, "failed", now=NOW + 20, result="tool crash")
    else:
        tasks.finish(database, claimed, "completed", now=NOW + 20, result="done")

    for rid in [origin_id, *joined_ids]:
        row = database.execute(
            "SELECT stage, admitted, task_id, release_count FROM proactive_observations WHERE id=?",
            (rid,),
        ).fetchone()
        assert row == ("admitted", 1, task_id, 0)
    assert observations.pending(database, [conn_id]) == []


@pytest.mark.parametrize("path_kind", ["wake_up", "routine"])
@pytest.mark.parametrize("cap", [1, 2, 3])
def test_poison_observation_stops_requeuing_at_max_release_cap(
    database: sqlite3.Connection,
    agent: Agent,
    monkeypatch: pytest.MonkeyPatch,
    path_kind: Literal["wake_up", "routine"],
    cap: int,
) -> None:
    monkeypatch.setattr(observations, "UNREAD_RELEASE_ENABLED", True)
    monkeypatch.setattr(observations, "MAX_UNREAD_RELEASES", cap)
    conn_id = _seed_connection(database)
    if path_kind == "routine":
        _seed_event_routine(database, conn_id, f"poison-r-{cap}")

    poison = _make_observation(
        connection_id=conn_id,
        thread_id=f"poison-{path_kind}-{cap}",
        version=f"poison-ver-{path_kind}-{cap}",
        subject="Malformed payload",
    )

    for attempt in range(cap + 2):
        origin = _make_observation(
            connection_id=conn_id,
            thread_id=f"poison-{path_kind}-{cap}",
            version=f"origin-{attempt}",
            occurred_at=NOW + attempt * 10,
        )
        enqueue_fn = events.enqueue if path_kind == "wake_up" else event_dispatch.enqueue
        task_id = enqueue_fn(agent, database, origin, NOW + attempt * 10)
        joined_to = enqueue_fn(agent, database, poison, NOW + attempt * 10 + 1)
        assert task_id is not None
        if attempt <= cap:
            assert joined_to == task_id
            tasks.fail(database, task_id, "poison prepare failure", now=NOW + attempt * 10 + 2)
        else:
            assert joined_to != task_id

    poison_id = observations.receipt_id(database, poison)
    assert poison_id is not None
    row = database.execute(
        "SELECT stage, admitted, release_count FROM proactive_observations WHERE id=?",
        (poison_id,),
    ).fetchone()
    assert row == ("admitted", 1, cap)
    assert all(obs.version != poison.version for obs in observations.pending(database, [conn_id]))


@pytest.mark.parametrize("path_kind", ["wake_up", "routine"])
def test_released_observations_re_admit_cleanly_into_fresh_task(
    database: sqlite3.Connection,
    agent: Agent,
    monkeypatch: pytest.MonkeyPatch,
    path_kind: Literal["wake_up", "routine"],
) -> None:
    monkeypatch.setattr(observations, "UNREAD_RELEASE_ENABLED", True)
    tag = f"readmit-{path_kind}"
    conn_id, dead_task_id, _, joined_ids = _seed_joined(
        database, agent, path_kind=path_kind, tag=tag, joined_count=2
    )

    tasks.stop(database, dead_task_id, now=NOW + 10)
    pending = observations.pending(database, [conn_id])
    assert len(pending) == 2

    enqueue_fn = events.enqueue if path_kind == "wake_up" else event_dispatch.enqueue
    re_admitted: list[str] = []
    for idx, obs in enumerate(pending):
        new_id = enqueue_fn(agent, database, obs, NOW + 20 + idx)
        assert new_id is not None and new_id != dead_task_id
        re_admitted.append(new_id)

    assert len(set(re_admitted)) == 1
    fresh_task_id = re_admitted[0]
    for rid in joined_ids:
        row = database.execute(
            "SELECT stage, task_id, release_count FROM proactive_observations WHERE id=?", (rid,)
        ).fetchone()
        assert row == ("admitted", fresh_task_id, 1)


def test_baseline_drops_unread_joined_observations_while_fixed_recovers_all(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def run_fault_batch(*, enabled: bool) -> int:
        trial_dir = tmp_path / f"unread-batch-{enabled}"
        trial_dir.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv("ATLAS_HOME", str(trial_dir))
        monkeypatch.setattr(observations, "UNREAD_RELEASE_ENABLED", enabled)
        with closing(connect()) as db:
            trial_agent = _make_agent(db, fake_openai)
            conn_id, t1, _, _ = _seed_joined(
                db, trial_agent, path_kind="wake_up", tag="b-wake", joined_count=5
            )
            tasks.fail(db, t1, "prepare crash", now=NOW + 10)
            _, t2, _, _ = _seed_joined(
                db, trial_agent, path_kind="routine", tag="b-rout", joined_count=5
            )
            tasks.stop(db, t2, now=NOW + 10)
            return len(observations.pending(db, [conn_id]))

    assert run_fault_batch(enabled=False) == 0
    assert run_fault_batch(enabled=True) == 10
