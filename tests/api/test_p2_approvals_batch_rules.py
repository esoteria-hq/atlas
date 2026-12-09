"""P2-5: Cross-session wake-up batch approvals and domain pattern auto-review rules."""

from __future__ import annotations

import time
from contextlib import closing

from atlas.api import card_groups
from atlas.store import approvals, auto_review_rules, chat_areas, db, sessions
from atlas.tools.action_decision import send_rules
from atlas.work_areas import WorkArea
from tests.api.rpc import Rpc
from tests.api.test_card_groups import a_card, follow_up, groups
from tests.api.test_card_groups import place as place


def test_non_chat_wake_up_email_cards_batch_across_sessions_on_same_account(
    rpc: Rpc, place: tuple[str, str]
) -> None:
    _chat_session, account = place
    now = time.time()
    with closing(db.connect()) as database:
        sessions.create_session(database, "wake-1", source="event", model="gpt-5", now=now)
        sessions.create_session(database, "wake-2", source="event", model="gpt-5", now=now)

    first = a_card(("wake-1", account), "email.send", follow_up("priya@acme.com"))
    second = a_card(("wake-2", account), "email.send", follow_up("sam@acme.com"))

    found = groups(rpc)
    first_group = found[first]
    assert first_group is not None
    assert first_group == found[second]
    assert first_group.startswith("own_work|email.send|")


def test_non_chat_cards_from_different_work_areas_do_not_merge_into_one_group(
    rpc: Rpc, place: tuple[str, str]
) -> None:
    _chat_session, account = place
    now = time.time()
    seeded: tuple[tuple[str, WorkArea], ...] = (
        ("wake-sales", "sales"),
        ("wake-mkt-1", "marketing"),
        ("wake-mkt-2", "marketing"),
    )
    with closing(db.connect()) as database:
        for sid, area in seeded:
            sessions.create_session(database, sid, source="job", model="gpt-5", now=now)
            chat_areas.started_from(database, sid, area=area, starter=None)

    sales_card = a_card(("wake-sales", account), "email.send", follow_up("buyer@acme.com"))
    mkt_one = a_card(("wake-mkt-1", account), "email.send", follow_up("editor@press.test"))
    mkt_two = a_card(("wake-mkt-2", account), "email.send", follow_up("host@podcast.test"))

    found = groups(rpc)
    assert found[sales_card] is not None
    assert found[mkt_one] is not None
    assert found[mkt_one] == found[mkt_two]
    assert found[sales_card] != found[mkt_one]


def test_domain_pattern_rule_covers_matching_recipients_and_respects_ask_first_and_floor() -> None:
    with closing(db.connect()) as database:
        sessions.create_session(database, "chat-1", source="chat", model="gpt-5", now=1.0)
        auto_review_rules.add_rule(
            database,
            "Send emails to @acme.com without a draft card",
            "allow_automatically",
            "settings",
            now=1.0,
        )
        one = approvals.create_card(
            database,
            session_id="chat-1",
            tool_call_id="tc-1",
            kind="email.send",
            account="user@atlas.test",
            connection_id="gmail-1",
            payload={"to": ["dana@acme.com"], "subject": "Hi", "body": "Checking in"},
            summary="Email Dana",
            now=2.0,
        )
        mixed = approvals.create_card(
            database,
            session_id="chat-1",
            tool_call_id="tc-2",
            kind="email.send",
            account="user@atlas.test",
            connection_id="gmail-1",
            payload={
                "to": ["dana@acme.com", "ceo@other.io"],
                "subject": "Hi",
                "body": "Checking in",
            },
            summary="Email Dana and CEO",
            now=3.0,
        )
        many = approvals.create_card(
            database,
            session_id="chat-1",
            tool_call_id="tc-3",
            kind="email.send",
            account="user@atlas.test",
            connection_id="gmail-1",
            payload={
                "to": [f"u{i}@acme.com" for i in range(11)],
                "subject": "Blast",
                "body": "Hi all",
            },
            summary="Email 11 people",
            now=4.0,
        )
        database.commit()

        assert send_rules.covered(database, one) is True
        assert send_rules.covered(database, mixed) is False
        assert send_rules.covered(database, many) is False

        auto_review_rules.add_rule(
            database,
            "Always ask first before emailing dana@acme.com",
            "ask_first",
            "settings",
            now=5.0,
        )
        database.commit()
        assert send_rules.covered(database, one) is False
        assert card_groups.group_of(database, one) is not None
