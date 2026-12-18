"""A card raised in a chat lives in that chat (`place: "chat"`); a card from Atlas's own work, a
routine's run or a page's ask box, lives on Approvals (`place: "approvals"`)
(docs/adr/2026-10-30-chat-cards-follow-one-card-workflow.md)."""

import hashlib
from contextlib import closing
from uuid import uuid4

from fastapi.testclient import TestClient

from atlas.store import approvals, db, sessions
from tests.api.google_accounts import connect_google
from tests.api.meeting_questions import ask_about_meeting
from tests.api.rpc import Rpc
from tests.api.test_page_asks import ask_about_page, dan
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI

ACCOUNT = "sam@acmecloud.com"
EMAIL = {
    "to": ["priya@northwind.io"],
    "cc": [],
    "bcc": [],
    "subject": "Q1 pricing after the pilot",
    "body": "Free for 20 minutes on Thursday?",
    "attachments": [],
}


def _card(session: str, connection: str, call: str) -> str:
    with closing(db.connect()) as database:
        return approvals.create_card(
            database,
            session_id=session,
            tool_call_id=call,
            connection_id=connection,
            account=ACCOUNT,
            kind="email.send",
            payload=EMAIL,
            summary="Email to priya@northwind.io: Q1 pricing after the pilot",
            now=1791558000,
        ).id


def test_a_card_says_whether_it_lives_in_a_chat_or_on_approvals(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    connection = connect_google(rpc, browser, fake_google, ACCOUNT)
    chat = rpc.call("session.create")["session_id"]
    fake_openai.reply("On it.")
    rpc.submit(chat, "Reply to Priya with the Q1 pricing.")
    with closing(db.connect()) as database:
        sessions.create_session(database, "routine-run", source="job", model="m", now=1791558000)
    in_chat = _card(chat, connection, "chat-call")
    from_routine = _card("routine-run", connection, "routine-call")

    places = {card["id"]: card["place"] for card in rpc.call("approval.list")["cards"]}

    assert places == {in_chat: "chat", from_routine: "approvals"}


def test_a_card_raised_from_a_pages_or_a_meetings_ask_box_lives_on_approvals(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    connection = connect_google(rpc, browser, fake_google, ACCOUNT)
    fake_openai.reply("On it.")
    page_ask = ask_about_page(rpc, dan(), "Email Dan the pilot terms.")["session_id"]
    meeting_id = rpc.call(
        "recording.register",
        {
            "recording_id": str(uuid4()),
            "title": "Acme renewal",
            "started_at": "2026-10-09T13:00:00Z",
            "ended_at": "2026-10-09T14:00:00Z",
            "sha256": hashlib.sha256(b"audio").hexdigest(),
        },
    )["recording"]["meeting_id"]
    fake_openai.reply("On it.")
    meeting_ask = ask_about_meeting(rpc, {"meeting_id": meeting_id, "text": "Email the guests."})
    from_page = _card(page_ask, connection, "page-call")
    from_meeting = _card(meeting_ask["session_id"], connection, "meeting-call")

    places = {card["id"]: card["place"] for card in rpc.call("approval.list")["cards"]}

    assert places == {from_page: "approvals", from_meeting: "approvals"}


def test_commerce_trigger_card_in_chat_routes_to_approvals_with_save_category(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    connection = connect_google(rpc, browser, fake_google, ACCOUNT)
    chat = rpc.call("session.create")["session_id"]
    fake_openai.reply("On it.")
    rpc.submit(chat, "Watch this price drop and cancel the trial.")
    with closing(db.connect()) as database:
        routed_id = approvals.create_card(
            database,
            session_id=chat,
            tool_call_id="commerce-trigger-call",
            connection_id=connection,
            account=ACCOUNT,
            kind="email.send",
            payload={**EMAIL, "place_in_approvals": True, "category": "save"},
            summary="Cancel streaming trial saving $144",
            now=1791558000,
        ).id

    cards = {card["id"]: card for card in rpc.call("approval.list")["cards"]}
    assert cards[routed_id]["place"] == "approvals"
    assert cards[routed_id]["category"] == "save"
