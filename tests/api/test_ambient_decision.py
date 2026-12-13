"""Unit tests for Jev's `learned_skip` decision hook in `atlas.api.ambient_decision`."""

from __future__ import annotations

import asyncio
import base64
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas import config
from atlas.api import ambient_decision
from atlas.connections.reach import Using
from atlas.integrations.providers import Providers
from atlas.integrations.typesafe import Answers, Noul, Question
from atlas.store import db, observations, open_items, sessions, tasks
from tests.fakes.clock import MovableClock

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
NOW_TS = NOW.timestamp()
ITEM = {"which_item": "item-1"}
NO_ITEM = {"which_item": "none"}


class _StubDecider:
    def __init__(self, *, yes: dict[str, float], picked: dict[str, str] | None = None) -> None:
        self.yes = yes
        self.picked = picked or {}
        self.calls: int = 0

    async def decide(
        self,
        model: str,
        state: str,
        questions: dict[str, Question],
        *,
        within: float,
    ) -> Answers:
        self.calls += 1
        return Answers(dict(self.yes), dict(self.picked), model)


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(b"k" * 32).decode())
    with closing(db.connect()) as conn:
        yield conn


def _create_open_item(
    database: sqlite3.Connection,
    *,
    asked_by_user: bool,
    cites: tuple[str, str] | None = None,
) -> open_items.Item:
    source = "chat" if asked_by_user else "event"
    session_id = f"sess-{source}-{cites[1] if cites else 'none'}"
    sessions.create_session(database, session_id, source=source, model="test", now=NOW_TS)
    msg_id = sessions.add_message(
        database,
        session_id,
        sessions.Message("user", "Watch this thread for updates"),
        now=NOW_TS,
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=msg_id,
        instruction="Watch this thread for updates",
        trigger=source,
        toolset="chat",
        owner="test",
        now=NOW_TS,
    )
    values: dict[str, object] = {
        "goal_key": f"watch-{session_id}",
        "text": "Watch this thread for updates",
        "done_when": "Resolved.",
        "waiting_on": "them",
    }
    if cites:
        conn_id, thread_id = cites
        values["source_refs"] = [
            {"source": "mail.thread", "connection_id": conn_id, "resource": thread_id}
        ]
    item = open_items.add(
        database,
        values,
        evidence="User asked." if asked_by_user else "Atlas noticed.",
        task_id=task.id,
        now=NOW_TS,
    )
    tasks.finish(database, task, "completed", now=NOW_TS, result="Tracking.")
    return item


def test_learned_skip_is_registered_in_rubric_and_asked_of_every_decided_source() -> None:
    assert "learned_skip" in ambient_decision.STOP
    assert "learned_skip" in ambient_decision.LIFTED_BY
    assert "learned_skip" in ambient_decision.STOPPED_BECAUSE
    assert ambient_decision.LIFTED_BY["learned_skip"] == {
        "asked_to_watch": "counts",
        "ends_item": "counts",
        "open_item": "counts",
        "buyer": "counts",
        "money": "counts",
        "problem": "likely",
    }
    assert (
        ambient_decision.STOPPED_BECAUSE["learned_skip"]
        == "what Atlas learned from past feedback says not to bring this kind of thing"
    )
    for source in ambient_decision.DECIDED:
        asked = ambient_decision.questions(source, [])
        assert "learned_skip" in asked, f"learned_skip missing for source {source}"
        question = asked["learned_skip"]
        assert isinstance(question, Noul)
        text = question.instructions
        assert "What Atlas has learned from past feedback" in text
        assert "Bring less" in text
        assert "learned_skip" in text
        assert "never `users_rule`" in text


@pytest.mark.parametrize(
    "scores",
    [
        {"date": 0.8, "learned_skip": 0.7},
        {"ask_or_promise": 0.9, "learned_skip": 0.85},
        {"date": 0.75, "ask_or_promise": 0.75, "learned_skip": 0.95},
        {"problem": 0.4, "ask_or_promise": 0.8, "learned_skip": 0.8},
    ],
)
def test_learned_skip_stops_marginal_changes_and_explains_why(scores: dict[str, float]) -> None:
    setting = config.decision_model()
    answers = Answers(scores, {}, "jev")

    assert ambient_decision.stops(answers, setting) == ["learned_skip"]
    assert ambient_decision.woke(answers, setting) is False
    why = ambient_decision.asleep_because(answers, setting)
    assert ambient_decision.STOPPED_BECAUSE["learned_skip"] in why
    assert f"learned_skip {scores['learned_skip']:.2f}" in why


def test_learned_skip_below_stop_threshold_does_not_stop() -> None:
    setting = config.decision_model()
    answers = Answers({"ask_or_promise": 0.6, "learned_skip": setting.stop_at - 0.01}, {}, "jev")

    assert ambient_decision.stops(answers, setting) == []
    assert ambient_decision.woke(answers, setting) is True


@pytest.mark.parametrize(
    ("scores", "picked", "expected_woke"),
    [
        ({"asked_to_watch": 0.3, "learned_skip": 0.95}, {}, True),
        ({"buyer": 0.3, "learned_skip": 0.95}, {}, True),
        ({"money": 0.3, "learned_skip": 0.95}, {}, True),
        ({"ends_item": 0.3, "learned_skip": 0.95}, ITEM, True),
        ({"open_item": 0.3, "learned_skip": 0.95}, ITEM, True),
        ({"problem": 0.5, "learned_skip": 0.95}, {}, True),
        ({"ends_item": 0.8, "ask_or_promise": 0.8, "learned_skip": 0.95}, {}, False),
        ({"ends_item": 0.8, "ask_or_promise": 0.8, "learned_skip": 0.95}, NO_ITEM, False),
        ({"open_item": 0.8, "ask_or_promise": 0.8, "learned_skip": 0.95}, {}, False),
        ({"open_item": 0.8, "ask_or_promise": 0.8, "learned_skip": 0.95}, NO_ITEM, False),
        ({"problem": 0.49, "learned_skip": 0.95}, {}, False),
    ],
)
def test_learned_skip_safety_lifts(
    scores: dict[str, float], picked: dict[str, str], expected_woke: bool
) -> None:
    setting = config.decision_model()
    answers = Answers(scores, picked, "jev")

    assert ambient_decision.woke(answers, setting) is expected_woke


def test_watched_item_matched_by_decider_wakes_even_with_learned_skip_one(
    database: sqlite3.Connection,
) -> None:
    item = _create_open_item(database, asked_by_user=True)
    assert ambient_decision.watched(database, item) is True

    obs = observations.Observation(
        "mail.changed",
        "conn-1",
        "msg-watched-matched",
        "v1",
        NOW_TS,
        {"message": {"subject": "Weekly digest on watched thread"}},
    )
    receipt = observations.receive(database, obs, NOW_TS)
    decider = _StubDecider(yes={"learned_skip": 1.0}, picked={"which_item": item.id})
    using = Using(database, Providers(), MovableClock(NOW))

    asyncio.run(ambient_decision.check(using, decider, [obs]))

    assert decider.calls == 1
    row = database.execute(
        "SELECT stage, closed_reason FROM proactive_observations WHERE id=?", (receipt.id,)
    ).fetchone()
    assert row == ("pending", None)
    decision = database.execute(
        "SELECT woke, item_id FROM ambient_decisions WHERE observation_id=?", (receipt.id,)
    ).fetchone()
    assert decision == (1, item.id)


def test_watched_item_citing_change_wakes_unasked_regardless_of_learned_skip(
    database: sqlite3.Connection,
) -> None:
    item = _create_open_item(database, asked_by_user=True, cites=("conn-1", "thr-watched"))
    assert ambient_decision.watched(database, item) is True

    obs = observations.Observation(
        "mail.changed",
        "conn-1",
        "msg-watched-cited",
        "v1",
        NOW_TS,
        {"message": {"thread_id": "thr-watched", "subject": "Digest on cited thread"}},
    )
    receipt = observations.receive(database, obs, NOW_TS)
    decider = _StubDecider(yes={"learned_skip": 1.0})
    using = Using(database, Providers(), MovableClock(NOW))

    asyncio.run(ambient_decision.check(using, decider, [obs]))

    assert decider.calls == 0
    decision = database.execute(
        "SELECT woke, item_id, model FROM ambient_decisions WHERE observation_id=?", (receipt.id,)
    ).fetchone()
    assert decision == (1, item.id, ambient_decision.WATCHED_ITEM)


def test_unwatched_marginal_change_is_cancelled_with_learned_skip_reason(
    database: sqlite3.Connection,
) -> None:
    obs = observations.Observation(
        "mail.changed",
        "conn-1",
        "msg-routine-noise",
        "v1",
        NOW_TS,
        {"message": {"subject": "Weekly newsletter reminder"}},
    )
    receipt = observations.receive(database, obs, NOW_TS)
    decider = _StubDecider(yes={"date": 0.7, "ask_or_promise": 0.6, "learned_skip": 0.9})
    using = Using(database, Providers(), MovableClock(NOW))

    asyncio.run(ambient_decision.check(using, decider, [obs]))

    row = database.execute(
        "SELECT stage, closed_reason FROM proactive_observations WHERE id=?", (receipt.id,)
    ).fetchone()
    assert row is not None
    assert row[0] == "cancelled"
    assert ambient_decision.STOPPED_BECAUSE["learned_skip"] in str(row[1])
