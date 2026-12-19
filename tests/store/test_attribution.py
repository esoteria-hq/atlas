from contextlib import closing

import pytest

from atlas.store import attribution, saved_drafts
from atlas.store.db import connect


@pytest.mark.parametrize("fate", ["acted as written", "acted after edits", "waiting", "set aside"])
def test_classify_non_pick_returns_none_for_acted_or_active_fates(fate: str) -> None:
    assert attribution.classify_non_pick(seen_at=None, fate=fate) is None
    assert (
        attribution.classify_non_pick(seen_at=100.0, fate=fate, user_wrote_while_open=True) is None
    )


@pytest.mark.parametrize(
    ("fate", "user_wrote"),
    [
        ("you handled it", False),
        ("handled elsewhere", False),
        ("expired", True),
        ("dismissed", True),
    ],
)
def test_classify_non_pick_user_acted_independently(fate: str, user_wrote: bool) -> None:
    assert (
        attribution.classify_non_pick(seen_at=10.0, fate=fate, user_wrote_while_open=user_wrote)
        == "user_acted_independently"
    )


def test_classify_non_pick_failed() -> None:
    assert attribution.classify_non_pick(seen_at=50.0, fate="failed") == "failed"


@pytest.mark.parametrize(
    ("dismiss_reason", "expected"),
    [
        ("wrong_time", "dismissed_wrong_time"),
        ("already_done", "dismissed_already_handled"),
        ("already_handled", "dismissed_already_handled"),
        ("not_needed", "dismissed_not_needed"),
        ("not_important", "dismissed_not_needed"),
        ("too_noisy", "dismissed_not_needed"),
        ("not_useful", "dismissed_not_needed"),
        ("stop_bringing", "dismissed_other"),
        ("something_else", "dismissed_other"),
        (None, "dismissed_other"),
    ],
)
def test_classify_non_pick_dismissed_reasons(
    dismiss_reason: str | None, expected: attribution.NonPickReason
) -> None:
    assert (
        attribution.classify_non_pick(
            seen_at=100.0,
            fate="dismissed",
            dismiss_reason=dismiss_reason,
        )
        == expected
    )


@pytest.mark.parametrize(
    ("fate", "seen_at", "expected"),
    [
        ("expired", None, "never_seen"),
        ("expired", 50.0, "seen_no_action"),
        ("left", None, "never_seen"),
        ("left", 50.0, "seen_no_action"),
        ("never seen", None, "never_seen"),
        ("seen and left", 50.0, "seen_no_action"),
    ],
)
def test_classify_non_pick_expired_and_left_split_by_seen(
    fate: str, seen_at: float | None, expected: attribution.NonPickReason
) -> None:
    assert attribution.classify_non_pick(seen_at=seen_at, fate=fate) == expected


@pytest.mark.parametrize("fate", ["withdrawn by Atlas", "cancelled", "other"])
def test_classify_non_pick_defaults_to_superseded(fate: str) -> None:
    assert attribution.classify_non_pick(seen_at=10.0, fate=fate) == "superseded"


def test_record_recent_and_for_card_round_trip() -> None:
    with closing(connect()) as database:
        first = attribution.record(
            database,
            surface="approval.revise",
            outcome="revised",
            now=100.0,
            run_id="run-1",
            session_id="sess-1",
            card_id="card-1",
            card_kind="email.send",
            routine_id="routine-1",
            skills=("follow-up", "tone"),
            subagents=("research",),
            harness_entries=("entry-a", "entry-b"),
            edit_ratio=0.35,
            edit_summary="shortened body",
            non_pick_reason=None,
        )
        second = attribution.record(
            database,
            surface="cards_log",
            outcome="dismissed",
            now=200.0,
            session_id="sess-1",
            card_id="card-1",
            card_kind="email.send",
            non_pick_reason="dismissed_wrong_time",
        )
        third = attribution.record(
            database,
            surface="approval.revise",
            outcome="revised",
            now=300.0,
            session_id="sess-2",
            card_id="card-2",
            card_kind="slack.send",
        )

        assert first.id.startswith("attr_")
        assert first.skills == ("follow-up", "tone")
        assert first.subagents == ("research",)
        assert first.harness_entries == ("entry-a", "entry-b")
        assert first.edit_ratio == 0.35
        assert first.edit_summary == "shortened body"

        assert [event.id for event in attribution.recent(database)] == [
            third.id,
            second.id,
            first.id,
        ]
        assert [event.id for event in attribution.recent(database, since=200.0)] == [
            third.id,
            second.id,
        ]
        assert [event.id for event in attribution.recent(database, surface="approval.revise")] == [
            third.id,
            first.id,
        ]
        assert [
            event.id for event in attribution.recent(database, surface="approval.revise", limit=1)
        ] == [third.id]
        assert attribution.recent(database, limit=0) == []

        assert attribution.for_card(database, "card-1") == [first, second]
        assert attribution.for_card(database, "card-missing") == []


def test_reconcile_saved_drafts_records_sent_matches_once_within_window() -> None:
    now = 200_000.0
    with closing(connect()) as database:
        saved_drafts.keep(
            database,
            session_id="sess-thread",
            account="rowan@example.com",
            recipients=["priya@acme.com"],
            subject="Contract",
            now=now - 3600.0,
            connection_id="conn-1",
            thread_id="thread-sent",
            draft_id="draft-1",
        )
        saved_drafts.keep(
            database,
            session_id="sess-draft-id",
            account="rowan@example.com",
            recipients=["dana@acme.com"],
            subject="Follow up",
            now=now - 7200.0,
            connection_id="conn-1",
            thread_id=None,
            draft_id="draft-sent",
        )
        saved_drafts.keep(
            database,
            session_id="sess-old",
            account="rowan@example.com",
            recipients=["old@acme.com"],
            subject="Expired",
            now=now - (50 * 3600.0),
            connection_id="conn-1",
            thread_id="thread-old",
            draft_id="draft-old",
        )
        saved_drafts.keep(
            database,
            session_id="sess-unsent",
            account="rowan@example.com",
            recipients=["other@acme.com"],
            subject="Still waiting",
            now=now - 1800.0,
            connection_id="conn-1",
            thread_id="thread-unsent",
            draft_id="draft-unsent",
        )

        recorded = attribution.reconcile_saved_drafts(
            database,
            sent_thread_ids={"thread-sent", "draft-sent", "thread-old"},
            now=now,
        )
        repeated = attribution.reconcile_saved_drafts(
            database,
            sent_thread_ids={"thread-sent", "draft-sent", "thread-old"},
            now=now + 60.0,
        )
        stored = attribution.recent(database)

    assert len(recorded) == 2
    assert {event.session_id for event in recorded} == {"sess-thread", "sess-draft-id"}
    assert all(event.outcome == "saved_draft_sent" for event in recorded)
    assert all(event.card_kind == "email.send" for event in recorded)
    assert all(event.created_at == now for event in recorded)
    assert repeated == []
    assert len(stored) == 2
