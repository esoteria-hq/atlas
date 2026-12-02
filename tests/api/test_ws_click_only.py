"""A spoken approve decides every card but money and rule cards
(docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md): every card says on the
wire whether it needs a click, `approval.decide` says whether the user pressed or spoke, the engine
refuses a spoken approve on a click-only card and changes nothing, and each decision keeps how it
was made. Find a time's spoken "Send the invite" is under the floor
(`docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`): said, an invite to more
than ten guests sends nothing and waits on its card, which the user then decides; a pressed one,
the user's click on the form that lists every guest, sends at once."""

import time
from contextlib import closing
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store import approvals, db
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.api.spoken_decisions import approve as approve_spoken
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD

ACCOUNT = "vivek@esoteria.ai"
TO_PRIYA = {
    "to": ["priya@acme.com"],
    "cc": [],
    "bcc": [],
    "subject": "Contract",
    "body": "Thursday works.",
    "attachments": [],
}
MEMO = {
    "app": "Brex",
    "action": "memo_set",
    "lines": [["Memo now", ""], ["New memo", "Dinner with Acme"]],
    "money": None,
    "warnings": [],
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


def a_card(place: tuple[str, str], kind: approvals.CardKind, payload: dict[str, Any]) -> str:
    session, connection = place
    with closing(db.connect()) as database:
        return approvals.create_card(
            database,
            session_id=session,
            tool_call_id="call-1",
            connection_id=connection,
            account=ACCOUNT,
            kind=kind,
            payload=payload,
            summary=f"A {kind} card",
            now=1791558000,
        ).id


def stored(card_id: str) -> approvals.Card:
    with closing(db.connect()) as database:
        card = approvals.find_card(database, card_id)
    assert card is not None
    return card


def test_every_card_says_whether_it_needs_a_click(rpc: Rpc, place: tuple[str, str]) -> None:
    one = a_card(place, "email.send", TO_PRIYA)
    many = a_card(place, "email.send", {**TO_PRIYA, "to": [f"rep{n}@acme.com" for n in range(11)]})
    memo = a_card(place, "finance.write", MEMO)

    click_only = {card["id"]: card["click_only"] for card in rpc.call("approval.list")["cards"]}

    assert click_only == {one: False, many: False, memo: True}


def test_a_spoken_approve_on_a_click_only_card_is_refused_and_changes_nothing(
    rpc: Rpc, place: tuple[str, str]
) -> None:
    memo = a_card(place, "finance.write", MEMO)

    with pytest.raises(RpcError) as refused:
        rpc.call("approval.decide", {"approval_id": memo, "decision": "approve", "by": "spoken"})

    assert refused.value.code == RpcErrorCode.NEEDS_A_CLICK
    assert refused.value.message == "This one needs a click."
    assert stored(memo).status == "pending"
    assert stored(memo).decided_by is None


def test_not_now_by_voice_still_works_on_a_click_only_card(
    rpc: Rpc, place: tuple[str, str]
) -> None:
    memo = a_card(place, "finance.write", MEMO)

    answer = rpc.call(
        "approval.decide", {"approval_id": memo, "decision": "not_now", "by": "spoken"}
    )

    assert answer["card"]["status"] == "pending"
    assert answer["card"]["set_aside_until"] is not None
    assert stored(memo).decided_by is None


def test_a_spoken_approve_sends_an_everyday_card_and_is_kept_as_spoken(
    rpc: Rpc, place: tuple[str, str]
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)

    answer = approve_spoken(rpc, {"id": email})

    assert answer["card"]["status"] == "sending"
    assert stored(email).decided_by == "spoken"


def test_a_decision_that_doesnt_say_how_is_a_press(rpc: Rpc, place: tuple[str, str]) -> None:
    email = a_card(place, "email.send", TO_PRIYA)

    rpc.call("approval.decide", {"approval_id": email, "decision": "approve"})

    assert stored(email).decided_by == "pressed"


ELEVEN_GUESTS = [f"guest{n}@acme.com" for n in range(11)]


def an_invite(connection: str, guests: list[str], **by: str) -> dict[str, Any]:
    return {
        "connection_id": connection,
        "title": "Pricing call",
        "start": "2026-10-20T15:00:00Z",
        "end": "2026-10-20T15:30:00Z",
        "attendees": guests,
        **by,
    }


def test_a_spoken_invite_to_more_than_ten_guests_waits_on_its_card(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    """Decision 2026-11-03 (.scratch/verification-2026-11-03/spec.md, 1): a send to more than ten
    people always gets a card, even when asked by voice."""
    connection = connect_google(rpc, browser, fake_google, ACCOUNT)
    request = {"request_id": str(uuid4())}

    invite = an_invite(connection, ELEVEN_GUESTS, by="spoken", **request)
    said = rpc.call("calendar.create", invite)
    again = rpc.call("calendar.create", invite)

    assert said["meeting"] is None
    card = said["card"]
    assert (card["kind"], card["status"]) == ("calendar.change", "pending")
    assert card["calendar"]["attendees"] == ELEVEN_GUESTS
    assert card["calendar"]["title"] == "Pricing call"
    assert again["card"]["id"] == card["id"]
    assert [c["id"] for c in rpc.call("approval.list")["cards"]] == [card["id"]]
    assert fake_google.calendar(ACCOUNT).changes == []

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    deadline = time.monotonic() + HANG_GUARD
    while not fake_google.calendar(ACCOUNT).changes:
        assert time.monotonic() < deadline, "the approved invite was never made"
        time.sleep(0.02)
    [made] = fake_google.calendar(ACCOUNT).changes
    assert len(made.body["attendees"]) == 11


def test_a_spoken_invite_to_ten_guests_is_created(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connection = connect_google(rpc, browser, fake_google, ACCOUNT)

    created = rpc.call("calendar.create", an_invite(connection, ELEVEN_GUESTS[:10], by="spoken"))

    assert created["meeting"]["title"] == "Pricing call"
    assert created["card"] is None
    assert len(fake_google.calendar(ACCOUNT).changes) == 1


@pytest.mark.parametrize("by", [{"by": "pressed"}, {}])
def test_a_pressed_invite_to_more_than_ten_guests_is_created(
    by: dict[str, str], rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connection = connect_google(rpc, browser, fake_google, ACCOUNT)

    created = rpc.call("calendar.create", an_invite(connection, ELEVEN_GUESTS, **by))

    assert created["meeting"]["title"] == "Pricing call"
    assert len(fake_google.calendar(ACCOUNT).changes) == 1


def test_an_invite_said_then_pressed_is_one_invitation(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connection = connect_google(rpc, browser, fake_google, ACCOUNT)
    request = {"request_id": str(uuid4())}

    said = rpc.call(
        "calendar.create", an_invite(connection, ["priya@acme.com"], by="spoken", **request)
    )
    pressed = rpc.call(
        "calendar.create", an_invite(connection, ["priya@acme.com"], by="pressed", **request)
    )

    assert pressed == said
    assert len(fake_google.calendar(ACCOUNT).changes) == 1
