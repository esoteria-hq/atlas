"""One card for many approvals (GLOSSARY: Card group;
docs/adr/2026-11-09-one-card-for-many-approvals.md): waiting cards of the same kind of action, in
the same account, from the same chat or piece of work share a group, which the desktop shows as
one card; its Send all (or Allow all) decides each with one press, each checked as any yes is. The
floor keeps its own cards: a send to many people, money and click-only cards never join one."""

import asyncio
import json
import sqlite3
import time
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.card_groups import group_of
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.approvals import approvals as carrying_out
from atlas.store import approvals, auto_review_blocks, db
from atlas.store.auto_review_blocks import FLOOR_HELD
from atlas.store.sessions import create_session
from tests.api.conftest import Waits
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import quiet_for, until

ACCOUNT = "rowan@example.com"
MEMO = {
    "app": "Brex",
    "action": "memo_set",
    "lines": [["Memo now", ""], ["New memo", "Dinner with Acme"]],
    "money": None,
    "warnings": [],
}


def follow_up(to: str | list[str]) -> dict[str, Any]:
    return {
        "to": [to] if isinstance(to, str) else to,
        "cc": [],
        "bcc": [],
        "subject": "Following up",
        "body": "Any thoughts on the proposal?",
        "attachments": [],
    }


@pytest.fixture
def place(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> tuple[str, str]:
    """A session and a Google connection to put cards in."""
    connection = connect_google(rpc, browser, fake_google, ACCOUNT)
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Noted.")
    rpc.submit(session, "Hello")
    return session, connection


def a_card(
    place: tuple[str, str],
    kind: approvals.CardKind,
    payload: dict[str, Any],
    *,
    session: str | None = None,
) -> str:
    in_session, connection = place
    with closing(db.connect()) as database:
        return approvals.create_card(
            database,
            session_id=session or in_session,
            tool_call_id="call-1",
            connection_id=connection,
            account=ACCOUNT,
            kind=kind,
            payload=payload,
            summary=f"A {kind} card",
            now=time.time(),
        ).id


def groups(rpc: Rpc) -> dict[str, str | None]:
    return {card["id"]: card["group"] for card in rpc.call("approval.list")["cards"]}


def stored(card_id: str) -> approvals.Card:
    with closing(db.connect()) as database:
        card = approvals.find_card(database, card_id)
    assert card is not None
    return card


def test_follow_ups_from_one_account_in_one_place_share_a_group(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    priya = a_card(place, "email.send", follow_up("priya@acme.com"))
    sam = a_card(place, "email.send", follow_up("sam@acme.com"))
    other_chat = rpc.call("session.create")["session_id"]
    fake_openai.reply("Noted.")
    rpc.submit(other_chat, "Hello")
    elsewhere = a_card(place, "email.send", follow_up("dana@acme.com"), session=other_chat)

    group = groups(rpc)

    assert group[priya] is not None
    assert group[priya] == group[sam]
    assert group[elsewhere] is not None
    assert group[elsewhere] != group[priya]


def test_the_floor_and_money_keep_their_own_cards(rpc: Rpc, place: tuple[str, str]) -> None:
    a_card(place, "email.send", follow_up("priya@acme.com"))
    many = a_card(place, "email.send", follow_up([f"buyer{n}@acme.com" for n in range(11)]))
    memo = a_card(place, "finance.write", MEMO)

    group = groups(rpc)

    assert group[many] is None
    assert group[memo] is None


def test_send_all_sends_each_follow_up_with_one_press(
    rpc: Rpc, place: tuple[str, str], fake_google: FakeGoogle
) -> None:
    ids = [a_card(place, "email.send", follow_up(f"buyer{n}@acme.com")) for n in range(3)]

    answer = rpc.call(
        "approval.decide_all",
        {"cards": [{"approval_id": each} for each in ids], "decision": "approve"},
    )

    assert sorted(card["id"] for card in answer["cards"]) == sorted(ids)
    assert answer["left"] == []
    assert {stored(each).decided_by for each in ids} == {"pressed"}
    until(lambda: len(fake_google.sent(ACCOUNT)) == 3)


def test_dismiss_all_dismisses_each(rpc: Rpc, place: tuple[str, str]) -> None:
    ids = [a_card(place, "email.send", follow_up(f"buyer{n}@acme.com")) for n in range(2)]

    rpc.call(
        "approval.decide_all",
        {"cards": [{"approval_id": each} for each in ids], "decision": "dismiss"},
    )

    assert {stored(each).status for each in ids} == {"dismissed"}


def test_a_card_outside_the_group_is_left_waiting(rpc: Rpc, place: tuple[str, str]) -> None:
    priya = a_card(place, "email.send", follow_up("priya@acme.com"))
    sam = a_card(place, "email.send", follow_up("sam@acme.com"))
    many = a_card(place, "email.send", follow_up([f"buyer{n}@acme.com" for n in range(11)]))

    answer = rpc.call(
        "approval.decide_all",
        {
            "cards": [{"approval_id": each} for each in (priya, sam, many)],
            "decision": "dismiss",
        },
    )

    assert [left["approval_id"] for left in answer["left"]] == [many]
    assert stored(many).status == "pending"
    assert stored(priya).status == stored(sam).status == "dismissed"


def test_a_card_with_no_group_first_is_refused_and_changes_nothing(
    rpc: Rpc, place: tuple[str, str]
) -> None:
    memo = a_card(place, "finance.write", MEMO)
    priya = a_card(place, "email.send", follow_up("priya@acme.com"))

    with pytest.raises(RpcError) as refused:
        rpc.call(
            "approval.decide_all",
            {"cards": [{"approval_id": memo}, {"approval_id": priya}], "decision": "approve"},
        )

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert stored(memo).status == stored(priya).status == "pending"


class HoldsTheFirst(Hold):
    """A hold only the first to reach it waits at."""

    def __init__(self) -> None:
        super().__init__()
        self._reached_once = False

    async def reach(self, *, session: str | None = None) -> None:
        if self._reached_once:
            return
        self._reached_once = True
        await super().reach(session=session)


def woken(fake_openai: FakeOpenAI, asked: int) -> list[str]:
    """What each wake since request `asked` told the model: its request's whole input."""
    return [
        text
        for text in (json.dumps(request["input"]) for request in fake_openai.requests[asked:])
        if "[The user pressed " in text
    ]


def test_send_all_in_a_chat_wakes_atlas_once_every_send_has_its_outcome(
    rpc: Rpc,
    place: tuple[str, str],
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    waits: Waits,
) -> None:
    """One press, one wake, once every card has its outcome, one Gmail couldn't confirm included,
    and the wake names each (driven 2026-11-09: three sends woke the chat twice; reviewed: two
    sent and the third ending unknown woke it never)."""
    ids = [a_card(place, "email.send", follow_up(f"buyer{n}@acme.com")) for n in range(3)]
    # One send waits out Gmail's rate limit while the other two go.
    fake_google.busy_gmail_sends(ACCOUNT, 1, retry_after=4)
    waits.hold = HoldsTheFirst()
    asked = len(fake_openai.requests)
    fake_openai.reply(ToolCall("SendToUser", {"content": "Two went.", "end_turn": True}))

    rpc.call(
        "approval.decide_all",
        {"cards": [{"approval_id": each} for each in ids], "decision": "approve"},
    )
    waits.hold.wait_reached()
    until(lambda: [stored(each).status for each in ids].count("sent") == 2)
    # Its try goes but Gmail's answer is lost, and Gmail can't say whether it went.
    fake_google.lose_send_response = True
    fake_google.fail_gmail_after(ACCOUNT, 0, 503)
    waits.hold.release()

    until(lambda: woken(fake_openai, asked))
    assert sorted(stored(each).status for each in ids) == ["sent", "sent", "unknown"]
    assert quiet_for(1, lambda: len(woken(fake_openai, asked)) > 1)
    [told] = woken(fake_openai, asked)
    for n in range(3):
        assert f"buyer{n}@acme.com" in told


def test_try_again_on_a_card_of_a_press_still_sending_wakes_atlas_with_its_new_outcome(
    rpc: Rpc,
    place: tuple[str, str],
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    waits: Waits,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The press waits for a card the user tried again, and wakes Atlas with how its try went,
    not with the outcome it replaced (formal/card_group_press, NothingLost)."""
    slow, fails = (a_card(place, "email.send", follow_up(f"buyer{n}@acme.com")) for n in range(2))
    failed = asyncio.Event()
    carry_out = carrying_out.execute

    async def first_try_fails(card: approvals.Card, *args: Any) -> approvals.Card:
        if card.id == slow:
            await failed.wait()
        elif not failed.is_set():
            fake_google.refuse_gmail(ACCOUNT, 400)
            try:
                return await carry_out(card, *args)
            finally:
                fake_google.heal_gmail(ACCOUNT)
                failed.set()
        return await carry_out(card, *args)

    monkeypatch.setattr("atlas.approvals.approvals.execute", first_try_fails)
    # The slow card waits out Gmail's rate limit while the other fails and is tried again.
    fake_google.busy_gmail_sends(ACCOUNT, 1, retry_after=4)
    waits.hold = HoldsTheFirst()
    asked = len(fake_openai.requests)
    fake_openai.reply(ToolCall("SendToUser", {"content": "Both went.", "end_turn": True}))

    rpc.call(
        "approval.decide_all",
        {"cards": [{"approval_id": slow}, {"approval_id": fails}], "decision": "approve"},
    )
    waits.hold.wait_reached()
    assert stored(fails).status == "failed"
    rpc.call(
        "approval.decide",
        {
            "approval_id": fails,
            "decision": "try_again",
            "expected_revision": stored(fails).content_revision,
        },
    )
    # A try again waits, on the engine's clock, until the failed try could no longer land.
    clock.now += timedelta(minutes=10)
    until(lambda: stored(fails).status == "sent")
    waits.hold.release()

    until(lambda: woken(fake_openai, asked))
    assert quiet_for(1, lambda: len(woken(fake_openai, asked)) > 1)
    [told] = woken(fake_openai, asked)
    assert "to buyer0@acme.com" in told
    assert "to buyer1@acme.com" in told
    assert "It was not sent" not in told


def test_a_press_sent_again_is_answered_as_the_first_was(rpc: Rpc, place: tuple[str, str]) -> None:
    ids = [a_card(place, "email.send", follow_up(f"buyer{n}@acme.com")) for n in range(3)]
    press = {
        "cards": [{"approval_id": each} for each in ids],
        "decision": "dismiss",
        "decision_id": "press-1",
    }

    first = rpc.call("approval.decide_all", press)
    again = rpc.call("approval.decide_all", press)

    assert again["left"] == first["left"] == []
    assert [card["id"] for card in again["cards"]] == [card["id"] for card in first["cards"]]


def test_two_accounts_or_two_kinds_never_share_a_group(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, place: tuple[str, str]
) -> None:
    session, _ = place
    other = connect_google(rpc, browser, fake_google, "sales@esoteria.ai")
    mine = a_card(place, "email.send", follow_up("priya@acme.com"))
    another_account = a_card((session, other), "email.send", follow_up("sam@acme.com"))
    another_kind = a_card(
        place, "calendar.change", {"action": "respond", "event_id": "e-1", "response": "accepted"}
    )

    group = groups(rpc)

    assert None not in (group[mine], group[another_account], group[another_kind])
    assert len({group[mine], group[another_account], group[another_kind]}) == 3


def test_there_is_no_spoken_approve_all(rpc: Rpc, place: tuple[str, str]) -> None:
    ids = [a_card(place, "email.send", follow_up(f"buyer{n}@acme.com")) for n in range(2)]

    with pytest.raises(RpcError) as refused:
        rpc.call(
            "approval.decide_all",
            {
                "cards": [{"approval_id": each} for each in ids],
                "decision": "approve",
                "by": "spoken",
            },
        )

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert {stored(each).status for each in ids} == {"pending"}


def an_auto_review_card(database: sqlite3.Connection, verdict: dict[str, Any]) -> approvals.Card:
    """An Auto Review card for a CRM change, kept beside the block that made it."""
    card = approvals.create_card(
        database,
        session_id="session-1",
        tool_call_id="call-1",
        connection_id=None,
        account="Atlas",
        kind="auto_review.action",
        payload={"tool": "crm_change", "arguments": {}, "reason": "Nobody asked for this."},
        summary="Move a deal",
        now=0,
    )
    block = auto_review_blocks.record(
        database,
        session_id="session-1",
        task_id="task-1",
        tool="crm_change",
        arguments={},
        account="hubspot-1",
        effect="changes",
        site=None,
        reason="Nobody asked for this.",
        proposed_allow_rule=None,
        verdict=verdict,
        review_failed=False,
        review_id="review-1",
        run_id=None,
        now=0,
    )
    auto_review_blocks.carded(database, block.id, card.id)
    return card


def an_answer(database: sqlite3.Connection, response: str) -> approvals.Card:
    """An answer to a meeting invitation, waiting on its card."""
    return approvals.create_card(
        database,
        session_id="session-1",
        tool_call_id="call-1",
        connection_id=None,
        account=ACCOUNT,
        kind="calendar.change",
        payload={"action": "respond", "event_id": "event-1", "response": response},
        summary=f"{response} a meeting",
        now=0,
    )


def test_an_accept_and_a_decline_dont_share_a_yes() -> None:
    with closing(db.connect()) as database:
        create_session(database, "session-1", source="chat", model="gpt-6-luna", now=0)
        accept = an_answer(database, "accepted")
        another = an_answer(database, "accepted")
        decline = an_answer(database, "declined")

        assert group_of(database, accept) == group_of(database, another)
        assert group_of(database, decline) not in (None, group_of(database, accept))


def test_auto_review_cards_one_allow_lets_go_share_a_group() -> None:
    with closing(db.connect()) as database:
        create_session(database, "session-1", source="chat", model="gpt-6-luna", now=0)
        one = an_auto_review_card(database, {"decision": "BLOCK"})
        two = an_auto_review_card(database, {"decision": "BLOCK"})
        held = an_auto_review_card(database, {"decision": FLOOR_HELD})

        assert group_of(database, one) is not None
        assert group_of(database, one) == group_of(database, two)
        assert group_of(database, held) is None
