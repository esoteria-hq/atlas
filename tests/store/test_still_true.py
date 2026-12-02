"""Still true? (.scratch/proactivity/spec.md): a card that waited is withdrawn instead of shown when
the user wrote on the thread that woke it after the card was made. Two emails on one thread are one
thread, though each is its own message: `test_thread_runs.py`."""

from contextlib import closing
from datetime import UTC, datetime

from atlas.store import execution_attention, execution_cards, observations
from atlas.store.db import connect
from tests.api.document_records import work

AT = datetime(2026, 10, 30, 18, 0, tzinfo=UTC)
NOW = AT.timestamp()


def mail(message: str, *, mine: bool, at: float) -> observations.Observation:
    return observations.Observation(
        "mail.changed",
        "acme-mail",
        message,
        message,
        at,
        {"message": {"thread_id": "kush-thread"}, "from_user": mine},
    )


def card_from(receipt: str) -> str:
    task = work("chat", "Reply to Kush", AT)
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,communication) VALUES(?,NULL,'Reply to Kush',?,'event',?,'A reply.')",
            (task.id, NOW, receipt),
        )
        database.commit()
    return task.id


def test_a_card_whose_thread_the_user_answered_meanwhile_is_withdrawn() -> None:
    with closing(connect()) as database:
        receipt = observations.receive(database, mail("m1", mine=False, at=NOW), NOW).id
    card = card_from(receipt)
    with closing(connect()) as database:
        assert not execution_cards.moved_on(database, card)
        observations.receive(database, mail("m2", mine=True, at=NOW + 600), NOW + 600)
        assert execution_cards.withdraw_if_moved_on(database, card, NOW + 700)
        assert execution_attention.find(database, card).dismissed


def test_someone_elses_later_email_on_the_thread_keeps_the_card() -> None:
    with closing(connect()) as database:
        receipt = observations.receive(database, mail("m1", mine=False, at=NOW), NOW).id
    card = card_from(receipt)
    with closing(connect()) as database:
        observations.receive(database, mail("m2", mine=False, at=NOW + 600), NOW + 600)
        assert not execution_cards.moved_on(database, card)
