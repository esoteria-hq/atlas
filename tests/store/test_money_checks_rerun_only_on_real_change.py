"""A card's money check runs again only on a real change to what it is about, and only while the
card is followed (docs/adr/2026-11-04-money-checks-rerun-only-on-a-real-change.md). Each test
replays a wave measured on the server, where re-checks filled the disk."""

import asyncio
import sqlite3
import uuid
from contextlib import closing, suppress
from datetime import UTC, datetime
from typing import cast

import pytest
from pydantic import BaseModel

from atlas.api.financial import recover
from atlas.api.live_sessions import LiveSessions
from atlas.harness.agent import Agent
from atlas.memory.files import path_of, read_raw, write_file
from atlas.memory.store import MemoryStore, memory_snapshot
from atlas.source_refs import SourceRef
from atlas.store import (
    approvals,
    execution_attention,
    execution_cards,
    financial,
    financial_corrections,
    missed_runs,
    next_checks,
    observations,
    open_items,
    round_wake_ups,
    stuck_cards,
    tasks,
)
from atlas.store.db import connect
from tests.store.test_financial import NOW, apply, finding, prepare, viewed
from tests.store.work_origins import asked, saved_routine, woken

# The passage `prepare`'s card says, which a finding may cite from the card.
_SAID = "order-7 pays 800 USD; direct costs 50 USD."


def _revision(database: sqlite3.Connection, key: str) -> int:
    """How many times the card's check was queued: its first, then each re-check."""
    found = financial.request(database, key)
    assert found is not None
    return int(found["revision"])


def _atlas_card(database: sqlite3.Connection, text: str = "Acme asked for a quote.") -> str:
    """An Atlas card of a wake-up's work, its result written: its check queued once."""
    task = woken(database)
    execution_cards.communicate(
        database, task.id, title="Acme's quote", text=text, category="grow", reason="", quiet=False
    )
    return task.id


def _item(database: sqlite3.Connection, task_id: str) -> open_items.Item:
    return open_items.add(
        database,
        {
            "goal_key": "acme-quote",
            "text": "Send Acme the quote.",
            "done_when": "Acme has the quote.",
            "waiting_on": "atlas",
            "check_at": NOW + 3600,
        },
        evidence="Acme asked for a quote.",
        task_id=task_id,
        now=NOW,
    )


def _change(change: observations.Observation, database: sqlite3.Connection) -> str:
    return observations.receive(database, change, NOW + 60).id


def _goes_ahead(database: sqlite3.Connection, receipt: str) -> None:
    """The change is admitted to the run it wakes, as `events.enqueue` admits it."""
    database.execute(
        "UPDATE proactive_observations SET task_id=?,admitted=1 WHERE id=?",
        (woken(database, directed=False).id, receipt),
    )


def test_a_missed_run_card_rewritten_ten_times_queues_no_money_check() -> None:
    with closing(connect()) as database:
        routine = saved_routine(database)
        cards = {
            missed_runs.tell(database, routine, NOW + slot * 900, missed_runs.LATE, NOW + slot)
            for slot in range(10)
        }
        assert len(cards) == 1
        card = cards.pop()
        assert financial.request(database, "execution:" + card) is None
        assert financial.due(database, NOW + 3600) == []


def test_work_that_ended_says_so_without_checking_its_money_again() -> None:
    with closing(connect()) as database:
        card = _atlas_card(database)
        before = _revision(database, "execution:" + card)
        stuck_cards.ended(database, card, "Its app was removed.", NOW)
        assert "This work ended before it finished." in str(
            database.execute(
                "SELECT communication FROM execution_cards WHERE task_id=?", (card,)
            ).fetchone()[0]
        )
        assert _revision(database, "execution:" + card) == before


def test_an_open_item_check_in_with_no_new_facts_queues_no_check() -> None:
    with closing(connect()) as database:
        card = _atlas_card(database)
        key = "execution:" + card
        item = _item(database, card)
        before = _revision(database, key)
        # What a check that found nothing new writes, then one that failed and tries again.
        item = open_items.change(
            database,
            item.id,
            item.revision,
            {"check_at": None, "check_reason": "the last check left no reason to look again"},
            evidence="The private check finished without resolving the outcome; it waits for news.",
            task_id=card,
            now=NOW + 60,
        )
        item = open_items.change(
            database,
            item.id,
            item.revision,
            {"check_at": NOW + 7200, "check_reason": "the last check failed; trying again"},
            evidence="The private check failed before verifying the outcome; retry it later.",
            task_id=card,
            now=NOW + 120,
        )
        assert _revision(database, key) == before
        # A real change: whose move it is now, then the item closing.
        item = open_items.change(
            database,
            item.id,
            item.revision,
            {"waiting_on": "them"},
            evidence="Atlas sent the quote; Acme decides.",
            task_id=card,
            now=NOW + 180,
        )
        assert _revision(database, key) == before + 1
        open_items.change(
            database,
            item.id,
            item.revision,
            {},
            evidence="Acme accepted the quote.",
            task_id=card,
            now=NOW + 240,
            resolution="fulfilled",
        )
        assert _revision(database, key) == before + 2


def test_a_blocked_card_is_not_revived_by_an_open_item_change() -> None:
    with closing(connect()) as database:
        card = _atlas_card(database)
        key = "execution:" + card
        item = _item(database, card)
        # Six failed checks block it.
        while (found := financial.request(database, key)) and found["state"] != "blocked":
            session = uuid.uuid4().hex
            assert financial.start(database, key, found["revision"], session, NOW)
            financial.fail(database, session, "The research could not finish.", NOW)
        before = financial.request(database, key)
        open_items.change(
            database,
            item.id,
            item.revision,
            {"waiting_on": "them", "next": "Wait for Acme."},
            evidence="Atlas sent the quote; Acme decides.",
            task_id=card,
            now=NOW + 60,
        )
        after = financial.request(database, key)
        assert after == before
        assert financial.due(database, NOW + 86400) == []


def _edit(database: sqlite3.Connection, key: str, summary: str) -> None:
    """The draft's own words change: a real change, which queues its check while it is followed."""
    database.execute(
        "UPDATE approvals SET summary=? WHERE id=?", (summary, key.removeprefix("approval:"))
    )


def _draft(database: sqlite3.Connection, work: str) -> str:
    """A draft the work in session `work` prepared, saying `_SAID`: its card key."""
    draft = approvals.create_card(
        database,
        session_id=work,
        tool_call_id="prepare",
        connection_id=None,
        account="user@example.test",
        kind="email.send",
        payload={"to": ["client@example.test"], "subject": "order-7", "body": _SAID},
        summary="Follow up order-7",
        now=NOW,
    )
    return "approval:" + draft.id


@pytest.mark.parametrize("parked", ["stopped", "blocked"])
def test_the_users_figure_on_a_shared_benefit_leaves_a_stopped_or_blocked_check_as_it_was(
    parked: str,
) -> None:
    # The user's figure on one card corrects the benefit every card of it shares; a card whose
    # check stopped with its work, or blocked after six failures, takes the figure but stays
    # unfollowed, so its next change starts no check (the correction used to move it to assessed,
    # and the change then reran research, a blocked card's six attempts afresh).
    with closing(connect()) as database:
        work = asked(database, "Follow up order-7.", now=NOW)
        corrected = prepare(database)
        key = _draft(database, work.session_id)
        apply(database, corrected, finding())
        apply(database, key, finding())
        _edit(database, key, "Follow up order-7 today")
        if parked == "stopped":
            tasks.stop(database, work.id, now=NOW + 1)
            found = financial.request(database, key)
            assert found is not None
            assert not financial.start(database, key, found["revision"], uuid.uuid4().hex, NOW)
        while (found := financial.request(database, key)) and found["state"] != parked:
            session = uuid.uuid4().hex
            assert financial.start(database, key, found["revision"], session, NOW)
            financial.fail(database, session, "The research could not finish.", NOW)

        assert financial_corrections.say(database, corrected, 60000, "USD", "grow", NOW + 60)

        found = financial.request(database, key)
        assert found is not None and found["state"] == parked
        assert viewed(database, key)["amount_cents"] == 60000
        _edit(database, key, "Follow up order-7 this week")
        found = financial.request(database, key)
        assert found is not None and found["state"] == parked
        assert financial.due(database, NOW + 86400) == []


def test_the_users_figure_on_a_shared_benefit_counts_as_a_set_aside_cards_check() -> None:
    # A check set aside until Home shows its card, holding an earlier finding, takes the user's
    # figure as its check: assessed, so showing the card later starts no research for a figure
    # the user already gave.
    with closing(connect()) as database:
        corrected, aside = prepare(database), prepare(database)
        apply(database, corrected, finding())
        apply(database, aside, finding())
        # Fixture: set aside with its finding, as the 202611041000 migration left status cards.
        database.execute("UPDATE financial_cards SET state='ignored' WHERE card_key=?", (aside,))

        assert financial_corrections.say(database, corrected, 60000, "USD", "grow", NOW + 60)

        found = financial.request(database, aside)
        assert found is not None and found["state"] == "assessed"
        assert viewed(database, aside)["amount_cents"] == 60000


@pytest.mark.parametrize("parked", ["stopped", "blocked"])
def test_a_late_read_of_a_changed_source_leaves_a_stopped_or_blocked_check_as_it_was(
    parked: str,
) -> None:
    # A check that read a source a change went ahead on is done again, but only while it is
    # still researching: a read recorded after it stopped with its work, or blocked after six
    # failures, under the session the card kept, used to queue it again with its attempts reset.
    with closing(connect()) as database:
        work = asked(database, "Follow up order-7.", now=NOW)
        key = _draft(database, work.session_id)
        session = ""
        while (found := financial.request(database, key)) and found["state"] != parked:
            session = uuid.uuid4().hex
            assert financial.start(database, key, found["revision"], session, NOW)
            if parked == "stopped":
                tasks.stop(database, work.id, now=NOW + 1)
            financial.fail(database, session, "The research could not finish.", NOW)
        before = financial.request(database, key)
        assert before is not None and before["session_id"] == session
        change = observations.Observation("mail.changed", "", "invoice-7", "v2", NOW + 60, {})
        _goes_ahead(database, _change(change, database))

        financial.remember(
            database,
            session,
            "receipt",
            _SAID,
            NOW + 90,
            (SourceRef(tool="email_read", resource="invoice-7"),),
        )

        found = financial.request(database, key)
        assert found is not None
        assert (found["state"], found["revision"], found["attempts"]) == (
            parked,
            before["revision"],
            before["attempts"],
        )
        assert financial.due(database, NOW + 86400) == []


def test_saving_a_memory_file_with_the_same_text_changes_nothing() -> None:
    MemoryStore().add("user", "Works at Acme as an account executive.")
    before = memory_snapshot()
    path = path_of("user")
    text = read_raw(path)
    assert text is not None
    write_file(path, text)
    assert memory_snapshot().revision == before.revision
    MemoryStore().add("user", "Sells to hospitals in Ohio.")
    assert memory_snapshot().revision != before.revision


class _NoClients:
    def tell_every_client(self, payload: BaseModel) -> None:
        pass


def test_an_unrelated_memory_rechecks_none_of_two_hundred_open_cards() -> None:
    with closing(connect()) as database:
        keys = [prepare(database, order=f"order-{n}") for n in range(200)]
        fingerprint = memory_snapshot().revision
        # Each card checked once, against memory as it was.
        database.execute(
            "UPDATE financial_cards SET state='assessed',assessed_revision=revision,"
            "profile_fingerprint=?",
            (fingerprint,),
        )
        before = {key: _revision(database, key) for key in keys}
        MemoryStore().add("memory", "No meetings before 9:00.")
        assert memory_snapshot().revision != fingerprint

        async def engine_runs_a_while() -> None:
            clock = lambda: datetime.fromtimestamp(NOW, UTC)  # noqa: E731 - a one-line clock reads plainer as a lambda
            sessions = cast(LiveSessions, _NoClients())
            running = asyncio.ensure_future(
                recover(cast(Agent, object()), database, clock, sessions)
            )
            # A quiet stretch for it to recheck any card it would.
            await asyncio.sleep(1.5)
            running.cancel()
            with suppress(asyncio.CancelledError):
                await running

        asyncio.run(engine_runs_a_while())
        assert {key: _revision(database, key) for key in keys} == before
        assert financial.due(database, NOW) == []


def test_a_memory_change_during_a_check_rechecks_only_that_card() -> None:
    with closing(connect()) as database:
        checking, other = prepare(database), prepare(database, order="order-8")
        session = uuid.uuid4().hex
        assert financial.start(database, checking, 1, session, NOW)
        fingerprint = memory_snapshot().revision
        financial.bind_profile(database, session, fingerprint)
        # The other card was checked before, against memory as it was.
        database.execute(
            "UPDATE financial_cards SET state='assessed',profile_fingerprint=? WHERE card_key=?",
            (fingerprint, other),
        )
        MemoryStore().add("memory", "No meetings before 9:00.")
        with pytest.raises(ValueError, match="Profile facts changed"):
            financial.check_profile(database, session, memory_snapshot().revision)
        assert [r["card_key"] for r in financial.due(database, NOW)] == [checking]
        assert _revision(database, other) == 1


def test_a_change_the_decision_model_cancels_rechecks_nothing_and_an_admitted_one_does() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        apply(database, key, finding(), evidence=_SAID)
        before = _revision(database, key)
        cancelled = observations.Observation("mail.changed", "", "invoice-7", "v2", NOW + 60, {})
        _change(cancelled, database)
        assert _revision(database, key) == before
        observations.cancel(database, cancelled, why="Nothing in it needs Atlas.")
        assert _revision(database, key) == before
        admitted = observations.Observation("mail.changed", "", "invoice-7", "v3", NOW + 90, {})
        _goes_ahead(database, _change(admitted, database))
        assert _revision(database, key) == before + 1
        assert [r["card_key"] for r in financial.due(database, NOW + 120)] == [key]


def test_a_change_that_woke_atlas_while_its_check_read_rechecks_it_even_if_found_atlas_own() -> (
    None
):
    """A change admitted to a Wake-up while the card's check was reading the same thread, then
    delivered again and found to be Atlas's own send (`graph_events`), still went ahead to a run:
    the check that read the thread before it is done again. A cancel never reaches a Wake-up
    that started (.scratch/state-machines/issues/16-wake-ups-and-waits.md)."""
    with closing(connect()) as database:
        key = prepare(database)
        request = financial.request(database, key)
        assert request is not None
        session = uuid.uuid4().hex
        assert financial.start(database, key, request["revision"], session, NOW)
        change = observations.Observation("mail.changed", "", "invoice-7", "v2", NOW + 60, {})
        _goes_ahead(database, _change(change, database))
        observations.cancel(database, change, why="Atlas's own send")
        before = _revision(database, key)
        financial.remember(
            database,
            session,
            "receipt",
            _SAID,
            NOW + 90,
            (SourceRef(tool="email_read", resource="invoice-7"),),
        )
        assert _revision(database, key) == before + 1


def test_a_dismissed_or_sent_card_is_no_longer_rechecked() -> None:
    with closing(connect()) as database:
        dismissed, sent = prepare(database), prepare(database, order="order-8")
        apply(database, dismissed, finding(), evidence=_SAID)
        apply(database, sent, finding(order="order-8"), evidence="order-8 pays 800 USD")
        dismissed_id, sent_id = dismissed.split(":", 1)[1], sent.split(":", 1)[1]
        approvals.dismiss(database, dismissed_id, now=NOW)
        card = approvals.find_card(database, sent_id)
        assert card is not None
        approvals.start_sending(database, sent_id, card.payload, now=NOW)
        approvals.finish(database, sent_id, "sent")
        before = {key: _revision(database, key) for key in (dismissed, sent)}
        # Both checks read the same thread, which changes.
        change = observations.Observation("mail.changed", "", "invoice-7", "v2", NOW + 60, {})
        _goes_ahead(database, _change(change, database))
        assert {key: _revision(database, key) for key in (dismissed, sent)} == before
        # Brought back, the dismissed card is followed again.
        approvals.undismiss(database, dismissed_id)
        again = observations.Observation("mail.changed", "", "invoice-7", "v3", NOW + 90, {})
        _goes_ahead(database, _change(again, database))
        assert _revision(database, dismissed) == before[dismissed] + 1


def test_an_atlas_card_the_user_dismissed_is_no_longer_rechecked() -> None:
    with closing(connect()) as database:
        card = _atlas_card(database)
        key = "execution:" + card
        item = _item(database, card)
        execution_attention.dismiss(database, card, NOW)
        before = _revision(database, key)
        open_items.change(
            database,
            item.id,
            item.revision,
            {"waiting_on": "them"},
            evidence="Atlas sent the quote; Acme decides.",
            task_id=card,
            now=NOW + 60,
        )
        assert _revision(database, key) == before


def _next_check(
    version: str, at: float, source: str = next_checks.SOURCE
) -> observations.Observation:
    """An Open item's Next check come due on the thread the card's check read, as
    `next_checks.observation` writes it (or the Round's own look at the item, as
    `round_wake_ups.observation` does): Atlas's own look, not a change in the app."""
    return observations.Observation(
        cast(observations.ObservationSource, source),
        "",
        "invoice-7",
        version,
        at,
        {"item": "acme-quote", "item_text": "Send Acme the quote.", "check_at": at},
        "check" if source == next_checks.SOURCE else "round",
    )


@pytest.mark.parametrize("source", [next_checks.SOURCE, round_wake_ups.SOURCE])
def test_an_open_items_next_check_on_a_thread_the_check_read_rechecks_nothing(
    source: str,
) -> None:
    # Live 2026-11-25: every hourly "nothing new" Next check on a PR's Open item was admitted on
    # the PR's mail thread, and the source-change trigger counted it as the thread changing: the
    # card from that thread had its money checked again each hour. The Round's own Wake-up on an
    # item is admitted on its thread the same way (`round_wake_ups.thread_of`).
    with closing(connect()) as database:
        key = prepare(database)
        apply(database, key, finding(), evidence=_SAID)
        before = _revision(database, key)
        for hour in range(3):
            look = _next_check(f"item:{hour}", NOW + hour, source)
            _goes_ahead(database, _change(look, database))
        assert _revision(database, key) == before
        assert financial.due(database, NOW + 86400) == []
        real = observations.Observation("mail.changed", "", "invoice-7", "v2", NOW + 60, {})
        _goes_ahead(database, _change(real, database))
        assert _revision(database, key) == before + 1


def test_a_next_check_during_a_check_leaves_it_running_and_a_real_change_restarts_it_once() -> None:
    # Live 2026-11-25: a Next check admitted on the thread while the card's check was reading it
    # queued the card again, which stopped the running check and started another, run after run.
    with closing(connect()) as database:
        key = prepare(database)
        request = financial.request(database, key)
        assert request is not None
        session = uuid.uuid4().hex
        assert financial.start(database, key, request["revision"], session, NOW)
        read = (SourceRef(tool="email_read", resource="invoice-7"),)
        financial.remember(database, session, "receipt", _SAID, NOW + 30, read)
        _goes_ahead(database, _change(_next_check("item:1", NOW + 60), database))
        financial.remember(database, session, "receipt-2", _SAID, NOW + 90, read)
        found = financial.request(database, key)
        assert found is not None
        assert (found["state"], found["session_id"], found["revision"]) == (
            "researching",
            session,
            request["revision"],
        )

        real = observations.Observation("mail.changed", "", "invoice-7", "v2", NOW + 120, {})
        _goes_ahead(database, _change(real, database))
        financial.remember(database, session, "receipt-3", _SAID, NOW + 150, read)
        assert _revision(database, key) == request["revision"] + 1
        assert [r["card_key"] for r in financial.due(database, NOW + 180)] == [key]
