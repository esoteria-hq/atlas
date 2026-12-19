from contextlib import closing

import pytest

from atlas.store import draft_revisions
from atlas.store.db import connect


def test_record_persists_revision_with_trimmed_words_and_json_payloads() -> None:
    before = {"subject": "Contract", "body": "Hi Priya,\n\nThanks for the call."}
    after = {"subject": "Contract", "body": "Hi Priya,\n\nThursday at 2 works."}

    with closing(connect()) as database:
        recorded = draft_revisions.record(
            database,
            card_id="card-1",
            card_kind="email.send",
            words="  make it shorter  \n",
            before_payload=before,
            after_payload=after,
            now=1000.0,
        )
        rows = draft_revisions.unconsumed(database)

    assert recorded.id.startswith("rev_")
    assert recorded.card_id == "card-1"
    assert recorded.card_kind == "email.send"
    assert recorded.words == "make it shorter"
    assert recorded.before_payload == before
    assert recorded.after_payload == after
    assert recorded.created_at == 1000.0
    assert recorded.consumed_at is None
    assert rows == [recorded]


@pytest.mark.parametrize("words", ["", "   ", "\t\n"])
def test_record_rejects_empty_words(words: str) -> None:
    with closing(connect()) as database:
        with pytest.raises(ValueError, match="words"):
            draft_revisions.record(
                database,
                card_id="card-1",
                card_kind="email.send",
                words=words,
                before_payload={"body": "old"},
                after_payload={"body": "new"},
                now=1000.0,
            )
        assert draft_revisions.count_unconsumed(database) == 0


def test_unconsumed_orders_newest_first_respects_limit_and_excludes_consumed() -> None:
    with closing(connect()) as database:
        first = draft_revisions.record(
            database,
            card_id="card-1",
            card_kind="email.send",
            words="shorter",
            before_payload={"body": "a"},
            after_payload={"body": "b"},
            now=100.0,
        )
        second = draft_revisions.record(
            database,
            card_id="card-2",
            card_kind="slack.send",
            words="warmer tone",
            before_payload={"text": "c"},
            after_payload={"text": "d"},
            now=200.0,
        )
        third = draft_revisions.record(
            database,
            card_id="card-3",
            card_kind="email.send",
            words="say Friday",
            before_payload={"body": "e"},
            after_payload={"body": "f"},
            now=300.0,
        )

        assert draft_revisions.count_unconsumed(database) == 3
        assert [row.id for row in draft_revisions.unconsumed(database, limit=2)] == [
            third.id,
            second.id,
        ]
        assert draft_revisions.unconsumed(database, limit=0) == []

        updated = draft_revisions.mark_consumed(database, [third.id], now=400.0)
        assert updated == 1
        assert draft_revisions.count_unconsumed(database) == 2
        assert [row.id for row in draft_revisions.unconsumed(database)] == [second.id, first.id]


def test_mark_consumed_is_idempotent_and_ignores_missing_or_empty_ids() -> None:
    with closing(connect()) as database:
        rev = draft_revisions.record(
            database,
            card_id="card-1",
            card_kind="email.send",
            words="cut greeting",
            before_payload={"body": "Hi,\nDone."},
            after_payload={"body": "Done."},
            now=100.0,
        )

        assert draft_revisions.mark_consumed(database, [], now=200.0) == 0
        assert draft_revisions.mark_consumed(database, ["rev_missing"], now=200.0) == 0
        assert draft_revisions.mark_consumed(database, [rev.id], now=250.0) == 1
        assert draft_revisions.mark_consumed(database, [rev.id], now=300.0) == 0

        [stored] = draft_revisions.recent(database)
        assert stored.consumed_at == 250.0


def test_recent_includes_consumed_and_filters_by_since_and_limit() -> None:
    with closing(connect()) as database:
        first = draft_revisions.record(
            database,
            card_id="card-1",
            card_kind="email.send",
            words="first",
            before_payload={"body": "1"},
            after_payload={"body": "1b"},
            now=100.0,
        )
        second = draft_revisions.record(
            database,
            card_id="card-2",
            card_kind="email.send",
            words="second",
            before_payload={"body": "2"},
            after_payload={"body": "2b"},
            now=200.0,
        )
        third = draft_revisions.record(
            database,
            card_id="card-3",
            card_kind="email.send",
            words="third",
            before_payload={"body": "3"},
            after_payload={"body": "3b"},
            now=300.0,
        )
        draft_revisions.mark_consumed(database, [second.id], now=250.0)

        all_recent = draft_revisions.recent(database)
        assert [row.id for row in all_recent] == [third.id, second.id, first.id]
        assert all_recent[1].consumed_at == 250.0

        since_rows = draft_revisions.recent(database, since=200.0)
        assert [row.id for row in since_rows] == [third.id, second.id]

        limited = draft_revisions.recent(database, since=200.0, limit=1)
        assert [row.id for row in limited] == [third.id]
