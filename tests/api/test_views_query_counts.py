"""Equivalence and bounded SQL query counts for batched `executions`, `card_views`, `card_lists`
and `trail_handlers` reads."""

import sqlite3
import uuid
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from atlas import config
from atlas.api import card_lists, card_views, executions, trail_handlers
from atlas.api.contracts.executions import ExecutionListParams
from atlas.api.contracts.trail import TrailListParams
from atlas.store import (
    action_reviews,
    approvals,
    auto_review_blocks,
    connections,
    execution_cards,
    financial_accounting,
    sessions,
    tasks,
)
from atlas.store.db import connect, transaction
from tests.fakes.clock import MovableClock

NOW = datetime(2026, 11, 14, 12, 0, tzinfo=UTC).timestamp()


@contextmanager
def traced_sql(database: sqlite3.Connection) -> Generator[list[str], None, None]:
    seen: list[str] = []
    database.set_trace_callback(seen.append)
    try:
        yield seen
    finally:
        database.set_trace_callback(None)


def _seed_connection(database: sqlite3.Connection) -> str:
    saved = connections.save_connection(
        database,
        provider="google",
        address="user@example.com",
        name="Work Gmail",
        scopes=("mail",),
        now=NOW,
    )
    return saved.id


def _seed_discussion(database: sqlite3.Connection, index: int) -> str:
    disc_sid = f"sess-disc-{index}"
    sessions.create_session(database, disc_sid, source="job", model="gpt", now=NOW - index)
    sessions.add_message(
        database, disc_sid, sessions.Message("user", "First question"), now=NOW - index
    )
    sessions.add_message(
        database,
        disc_sid,
        sessions.Message(
            "assistant",
            "First answer",
            tool_calls=(sessions.ToolCall("tc-1", "Search", '{"q":"a"}'),),
        ),
        now=NOW - index + 1,
    )
    sessions.add_message(
        database,
        disc_sid,
        sessions.Message("tool", "ok", tool_call_id="tc-1"),
        now=NOW - index + 2,
    )
    sessions.add_message(
        database, disc_sid, sessions.Message("user", "Second question"), now=NOW - index + 3
    )
    sessions.add_message(
        database, disc_sid, sessions.Message("assistant", "Second answer"), now=NOW - index + 4
    )
    return disc_sid


def _seed_followups(database: sqlite3.Connection, root_id: str, index: int) -> None:
    for step in range(2):
        fsid = f"sess-fu-{index}-{step}"
        sessions.create_session(database, fsid, source="job", model="gpt", now=NOW - index + step)
        fmsg = sessions.add_message(
            database, fsid, sessions.Message("user", f"Followup {step}"), now=NOW - index + step
        )
        fu = tasks.begin(
            database,
            session_id=fsid,
            message_id=fmsg,
            instruction=f"Followup {step}",
            trigger="job",
            toolset="discussion",
            owner="atlas",
            now=NOW - index + step,
        )
        tasks.finish(database, fu, "completed", now=NOW - index + step, result="Done")
        with transaction(database):
            database.execute("INSERT INTO execution_followups VALUES(?,?)", (fu.id, root_id))


def _seed_execution_with_review(
    database: sqlite3.Connection,
    index: int,
    conn_id: str,
    *,
    with_discussion: bool = False,
) -> tuple[str, str]:
    sid = f"sess-exec-{index}"
    sessions.create_session(database, sid, source="event", model="gpt", now=NOW - index)
    msg_id = sessions.add_message(
        database, sid, sessions.Message("user", f"Event {index}"), now=NOW - index
    )
    root = tasks.begin(
        database,
        session_id=sid,
        message_id=msg_id,
        instruction=f"Handle event {index}",
        trigger="event",
        toolset="proactive",
        owner="atlas",
        now=NOW - index,
    )
    child = tasks.begin(
        database,
        session_id=sid,
        message_id=msg_id,
        instruction="Subagent research",
        trigger="job",
        toolset="child",
        owner="atlas",
        now=NOW - index,
        parent_id=root.id,
    )
    disc_sid = _seed_discussion(database, index) if with_discussion else None
    with transaction(database):
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,"
            "discussion_session_id,origin_kind,origin_id,visible,communication,shown_at) "
            "VALUES(?,NULL,?,?,?,'event','obs',1,?,?)",
            (root.id, f"Result {index}", NOW - index, disc_sid, f"Summary {index}", NOW - index),
        )
    _seed_followups(database, root.id, index)
    tasks.finish(database, child, "completed", now=NOW - index, result="Done")
    tasks.finish(database, root, "completed", now=NOW - index, result="Done")
    card = approvals.create_card(
        database,
        session_id=sid,
        tool_call_id=f"call-{index}",
        connection_id=conn_id,
        account="user@example.com",
        kind="email.send",
        payload={"to": [f"person{index}@example.com"], "subject": f"Hi {index}", "body": "Hello"},
        summary=f"Email person{index}@example.com",
        now=NOW - index,
    )
    action_reviews.bind(database, card.id, child)
    if index % 2 == 0:
        block = auto_review_blocks.record(
            database,
            session_id=sid,
            task_id=child.id,
            tool="SendEmail",
            arguments={"to": [f"person{index}@example.com"]},
            account="user@example.com",
            effect="send",
            site=None,
            reason="External recipient",
            proposed_allow_rule=None,
            verdict={"decision": "ASK_USER", "reason": "External recipient"},
            review_failed=False,
            review_id=uuid.uuid4().hex,
            run_id=None,
            now=NOW - index,
        )
        auto_review_blocks.carded(database, block.id, card.id)
    return root.id, card.id


def _fake_connection(database: sqlite3.Connection) -> Any:
    clock = MovableClock(datetime.fromtimestamp(NOW, UTC))
    return SimpleNamespace(database=database, accounts=SimpleNamespace(clock=clock))


def test_cards_viewed_matches_single_card_and_uses_bounded_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config.save_rep_timezone("UTC")
    with closing(connect()) as database:
        conn_id = _seed_connection(database)
        for idx in range(5):
            _seed_execution_with_review(database, idx, conn_id)
        small_cards = approvals.waiting_cards(database)
        with traced_sql(database) as small_sql:
            small_views = card_views.cards_viewed(database, small_cards, now=NOW)

        for idx in range(5, 25):
            _seed_execution_with_review(database, idx, conn_id)
        many_cards = approvals.waiting_cards(database)
        view_calls = 0
        real_card_view = card_views.card_view

        def counting_card_view(*args: Any, **kwargs: Any) -> Any:
            nonlocal view_calls
            view_calls += 1
            return real_card_view(*args, **kwargs)

        monkeypatch.setattr(card_views, "card_view", counting_card_view)
        with traced_sql(database) as many_sql:
            many_views = card_views.cards_viewed(database, many_cards, now=NOW)
        monkeypatch.setattr(card_views, "card_view", real_card_view)

        assert len(small_views) == 5
        assert len(many_views) == 25
        assert view_calls == len(many_cards)
        assert len(many_sql) == len(small_sql)
        assert len(many_sql) < 70
        for card, batched in zip(many_cards[:5], many_views[:5], strict=True):
            single = card_views.card_viewed(database, card, now=NOW)
            assert batched == single


def test_cards_waiting_uses_bounded_queries() -> None:
    config.save_rep_timezone("UTC")
    with closing(connect()) as database:
        conn_id = _seed_connection(database)
        for idx in range(5):
            _seed_execution_with_review(database, idx, conn_id)
        with traced_sql(database) as small_sql:
            small = card_lists.cards_waiting(database, now=NOW)

        for idx in range(5, 25):
            _seed_execution_with_review(database, idx, conn_id)
        with traced_sql(database) as many_sql:
            many = card_lists.cards_waiting(database, now=NOW)

        assert len(small) == 5 and len(many) == 25
        assert len(many_sql) == len(small_sql)


def test_executions_cards_listed_matches_view_and_uses_bounded_queries() -> None:
    config.save_rep_timezone("UTC")
    with closing(connect()) as database:
        conn_id = _seed_connection(database)
        conn = _fake_connection(database)
        for idx in range(4):
            _seed_execution_with_review(database, idx, conn_id, with_discussion=True)
        with traced_sql(database) as small_sql:
            small = executions.cards_listed(conn, ExecutionListParams())

        for idx in range(4, 20):
            _seed_execution_with_review(database, idx, conn_id, with_discussion=idx < 10)
        with traced_sql(database) as many_sql:
            many = executions.cards_listed(conn, ExecutionListParams())

        assert len(small.cards) == 4 and len(many.cards) == 20
        assert len(many_sql) <= len(small_sql) + 5
        assert len(many_sql) < 120

        listed_all = executions.cards_listed(
            conn, ExecutionListParams(discussion="all", followups="all")
        )
        sample = execution_cards.find(database, many.cards[0].id)
        assert sample is not None
        full = executions.view(conn, sample)
        matching_all = next(c for c in listed_all.cards if c.id == sample.task_id)
        assert matching_all == full.model_copy(
            update={"discussion": [m.model_copy(update={"parts": []}) for m in full.discussion]}
        )
        listed_trimmed = executions.cards_listed(
            conn, ExecutionListParams(discussion="newest", followups="live")
        )
        matching_newest = next(c for c in listed_trimmed.cards if c.id == sample.task_id)
        assert matching_newest.discussion_left_out == 2
        assert len(matching_newest.discussion) == 2
        assert [m.text for m in matching_newest.discussion] == ["Second question", "Second answer"]
        assert matching_newest.followups_left_out == 1
        assert len(matching_newest.followups) == 1


def test_trail_answers_batches_opens_and_computes_in_play_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config.save_rep_timezone("UTC")
    with closing(connect()) as database:
        conn_id = _seed_connection(database)
        for idx in range(25):
            sid = f"sess-sent-{idx}"
            sessions.create_session(database, sid, source="chat", model="gpt", now=NOW - idx)
            card = approvals.create_card(
                database,
                session_id=sid,
                tool_call_id=f"sent-call-{idx}",
                connection_id=conn_id,
                account="user@example.com",
                kind="email.send",
                payload={"to": [f"a{idx}@example.com"], "subject": "Hi", "body": "Body"},
                summary=f"Email a{idx}@example.com",
                now=NOW - idx,
            )
            with transaction(database):
                database.execute(
                    "UPDATE approvals SET status='sent', decided_at=?, result_link=? WHERE id=?",
                    (NOW - idx, f"https://mail.google.com/mail/u/0/#sent/{idx}", card.id),
                )
        non_https_sid = "sess-non-https"
        sessions.create_session(database, non_https_sid, source="chat", model="gpt", now=NOW - 100)
        non_https = approvals.create_card(
            database,
            session_id=non_https_sid,
            tool_call_id="non-https-call",
            connection_id=conn_id,
            account="user@example.com",
            kind="email.send",
            payload={"to": ["b@example.com"], "subject": "Hi", "body": "Body"},
            summary="Email b@example.com",
            now=NOW - 100,
        )
        with transaction(database):
            database.execute(
                "UPDATE approvals SET status='sent', decided_at=?, result_link=? WHERE id=?",
                (NOW - 100, "http://example.com/not-https", non_https.id),
            )

        in_play_calls = 0
        real_in_play: Callable[..., Any] = financial_accounting.in_play

        def counting_in_play(*args: Any, **kwargs: Any) -> Any:
            nonlocal in_play_calls
            in_play_calls += 1
            return real_in_play(*args, **kwargs)

        monkeypatch.setattr(financial_accounting, "in_play", counting_in_play)
        with traced_sql(database) as sql:
            results = trail_handlers.trail_answers(
                database,
                [TrailListParams(limit=10)],
                now=NOW,
                every_page_of=[TrailListParams(limit=10)],
            )

        assert in_play_calls == 1
        assert len(results) >= 4
        # Each page words its own cards: a fixed few reads a page, none a card.
        assert len(sql) < 70
        first_page_opens = [r.opens for r in results[0].records if r.opens is not None]
        assert len(first_page_opens) == 10
        assert all(
            o.app == "Gmail" and o.url.startswith("https://mail.google.com/")
            for o in first_page_opens
        )
        all_ids = {r.id: r.opens for page in results[1:] for r in page.records}
        assert all_ids[f"card:{non_https.id}"] is None
