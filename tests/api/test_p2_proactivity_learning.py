"""P2-4: Front-gate LESSONS.md, structured dismiss rules, and draft edit diff metrics."""

from __future__ import annotations

from contextlib import closing
from datetime import UTC

from atlas.api import ambient_decision
from atlas.connections.reach import Using
from atlas.memory import lessons
from atlas.store import cards_log, cards_log_view, observations
from atlas.store.db import connect
from tests.api.conftest import MovableClock, Rpc
from tests.api.test_dismiss_reason import (
    _preferences,  # pyright: ignore[reportPrivateUsage] - test reads saved preferences
    result_card,
)
from tests.store.cards_log_records import DAY, NOW, draft, sent, wake_up


def test_decision_state_includes_active_lessons_block(clock: MovableClock) -> None:
    today = clock.now.date()
    lessons.edit(
        [
            lessons.Add(
                section="bring_less",
                words="Weekly marketing digests rarely get acted on.",
                why="Observed across past weeks.",
                evidence=lessons.Evidence(
                    since=today,
                    checked=today,
                    seen=5,
                    acted=0,
                    dismissed=4,
                    cards=("c1", "c2", "c3"),
                ),
            )
        ],
        by="review",
        now=clock.now,
        forgotten=lambda _: False,
    )
    obs = observations.Observation(
        source="mail.changed",
        connection_id="gmail-1",
        resource="msg-1",
        version="v1",
        occurred_at=clock.now.timestamp(),
        context={"message": {"subject": "Weekly digest", "sender": {"address": "news@acme.com"}}},
    )
    with closing(connect()) as database:
        using = Using(
            database,
            providers=None,  # pyright: ignore[reportArgumentType] - state() does not use providers
            clock=clock,
        )
        text = ambient_decision.state(using, obs, [])

    assert "What Atlas has learned from past feedback" in text
    assert "Weekly marketing digests rarely get acted on." in text


def test_stop_bringing_includes_structured_sender_and_source(rpc: Rpc, clock: MovableClock) -> None:
    obs = observations.Observation(
        source="mail.changed",
        connection_id="gmail-1",
        resource="msg-2",
        version="v1",
        occurred_at=clock.now.timestamp(),
        context={
            "message": {
                "subject": "Weekly newsletter",
                "sender": {"address": "digest@acme.com"},
            }
        },
    )
    with closing(connect()) as database:
        receipt = observations.receive(database, obs, clock.now.timestamp())
        obs_id = receipt.id
    card = result_card(clock.now, title="Acme weekly newsletter")
    with closing(connect()) as database:
        database.execute("UPDATE execution_cards SET origin_id=? WHERE task_id=?", (obs_id, card))
        database.commit()

    answer = rpc.call("execution.attention", {"task_id": card, "action": "stop_bringing"})

    assert answer["accepted"] is True
    prefs = _preferences()
    expected = (
        'Stop bringing me cards like "Acme weekly newsletter".'
        " (from digest@acme.com, via mail.changed)"
    )
    assert expected in prefs


def test_draft_edit_summary_captures_structure_without_raw_words() -> None:
    card = draft(wake_up("pricing"))
    sent(card, at=NOW + 60, body="Hi Dana, call me Thursday?")

    with closing(connect()) as database:
        found = cards_log.lines(database, NOW - DAY, NOW + 2 * DAY)
    [edited] = [line for line in found if line.card_id == card]

    assert edited.fate == "acted after edits"
    assert edited.edit_summary is not None
    assert "shortened body by" in edited.edit_summary
    assert "Thursday" not in edited.edit_summary
    assert "Thursday" not in repr(edited)

    rendered = cards_log_view.render(found, cards_log.numbers(found, days=3), UTC)
    assert "shortened body by" in rendered
    assert "Thursday" not in rendered
