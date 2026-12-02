"""After the upgrade, work the cloud computer time running out took off its card's wait waits on
that card again, or carries on as the decision made while it sat paused would have, its stuck
card gone; work that paused on its own stays paused (live 2026-11-10: four email cards' work sat
paused, and Send woke nothing)."""

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import action_reviews, approvals, execution_cards, stuck_cards, tasks
from atlas.store.db import MIGRATIONS, migrate, open_database
from tests.store.legacy_cards import create_legacy_card, send_legacy_card
from tests.store.test_notifications import card_work

UPGRADE = "202611111200_card_work_back_from_computer_time.sql"
PAUSED_AT = 10.0
# The stuck card's reason the release before wrote, which the upgrade looks for.
_OLD_REASON = "This work used up the cloud computer time it was given, so it paused."


def _before(tmp_path: Path) -> Path:
    before = tmp_path / "before"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < UPGRADE:
            shutil.copy(migration, before)
    return before


def _with_card(database: sqlite3.Connection) -> tuple[tasks.Task, str]:
    task = card_work(database)
    # Written as the release before wrote it, without today's columns.
    card = create_legacy_card(
        database,
        session_id=task.session_id,
        tool_call_id="call-1",
        connection_id=None,
        account="user@acme.com",
        kind="email.send",
        payload={"to": ["priya@acme.com"], "subject": "Pricing", "body": "Hi Priya"},
        summary="Email to priya@acme.com: Pricing",
        now=2,
    )
    database.execute(
        "INSERT INTO action_reviews VALUES (?,?,?)", (card.id, task.id, '["Send Priya pricing"]')
    )
    return task, card.id


def _paused_for_computer_time(database: sqlite3.Connection, task: tasks.Task) -> None:
    """As the release before left work whose computer time ran out: the budget wait, its card
    stuck with Try again."""
    database.execute(
        "UPDATE tasks SET status='waiting',wait_reason='budget',owner=NULL,epoch=epoch+1,"
        "updated_at=? WHERE id=?",
        (PAUSED_AT, task.id),
    )
    # Marked and shown without today's notice, which reads columns the release before lacks.
    card = execution_cards.owning_card(database, task.id, discussions=False)
    assert card is not None
    stuck_cards.mark(database, card, _OLD_REASON, fix="try_again", now=PAUSED_AT, by=task.id)
    execution_cards.surface(database, card, PAUSED_AT, urgent=True)


def _decide(database: sqlite3.Connection, card_id: str, how: str, *, at: float) -> None:
    """The user's press before the upgrade, as the release before kept it."""
    send_legacy_card(
        database, card_id, "sent" if how == "sent" else "unknown", now=at, problem="Quiet."
    )


def _state(database: sqlite3.Connection, task: tasks.Task) -> tuple[str, str | None, bool]:
    found = tasks.find(database, task.id)
    assert found is not None
    return found.status, found.wait_reason, stuck_cards.find(database, task.id) is not None


@pytest.mark.no_database
def test_paused_card_work_goes_back_to_its_card_or_carries_on_as_its_decision_said(
    tmp_path: Path,
) -> None:
    with closing(open_database()) as database:
        migrate(database, _before(tmp_path))
        pending, pending_card = _with_card(database)
        sent, sent_card = _with_card(database)
        unsure, unsure_card = _with_card(database)
        earlier, earlier_card = _with_card(database)
        cardless = card_work(database)
        stopped, _ = _with_card(database)
        _decide(database, earlier_card, "sent", at=PAUSED_AT - 5)
        for task in (pending, sent, unsure, earlier, cardless, stopped):
            _paused_for_computer_time(database, task)
        database.execute("UPDATE tasks SET stop_requested=1 WHERE id=?", (stopped.id,))
        _decide(database, sent_card, "sent", at=PAUSED_AT + 5)
        _decide(database, unsure_card, "unknown", at=PAUSED_AT + 5)

        migrate(database)
        upgraded = [
            _state(database, task) for task in (pending, sent, unsure, earlier, cardless, stopped)
        ]
        database.executescript(f"BEGIN;\n{(MIGRATIONS / UPGRADE).read_text()}\nCOMMIT;")
        again = [
            _state(database, task) for task in (pending, sent, unsure, earlier, cardless, stopped)
        ]

        approvals.start_sending(database, pending_card, {}, now=30, by="pressed")
        approvals.finish(database, pending_card, "sent")
        action_reviews.settle(database, pending_card, now=31)
        decided = _state(database, pending)

    assert upgraded == [
        ("waiting", "approval", False),
        ("ready", None, False),
        ("waiting", "reconciliation", False),
        ("waiting", "budget", True),
        ("waiting", "budget", True),
        ("waiting", "budget", True),
    ]
    assert again == upgraded
    assert decided == ("ready", None, False)
