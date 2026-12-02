"""A Comeback's card lives in the user's chat, which reports Seen as Needs you and Home do
(`card.seen`): the engine keeps it, and the Cards log reads the card as seen, so its fate counts
(.scratch/proactivity-lessons/spec.md, The Cards log)."""

from contextlib import closing
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from atlas.store import cards_log
from atlas.store.db import connect
from tests.api.comeback_chats import at, chat_with_item, ended, is_comeback, wait_until
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

DRAFT = {
    "to": ["front-desk@harbour.pt"],
    "subject": "Two rooms in May",
    "body": "Hello,\n\nDo you have two rooms for 12 to 15 May?",
}


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(10))


def test_a_comebacks_card_the_chat_reported_seen_reads_seen_in_the_cards_log(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    connect_google(rpc, browser, fake_google, "sam@acmecloud.com", name="Sam Patel")
    session, item = chat_with_item(fake_openai, rpc, at(11).timestamp())
    fake_openai.reply(ToolCall("email_send", DRAFT, call_id="call-harbour"), when=is_comeback)
    fake_openai.reply("", when=is_comeback)
    clock.now = at(11, 5)
    wait_until(lambda: ended(item))
    [card] = [c for c in rpc.call("approval.list")["cards"] if c["session_id"] == session]

    clock.now += timedelta(minutes=1)
    rpc.call("card.seen", {"cards": [{"card_id": card["id"], "card": "approval"}]})

    with closing(connect()) as database:
        lines = cards_log.lines(database, at(10).timestamp(), at(12).timestamp())
    [line] = [each for each in lines if each.card_id == card["id"]]
    assert (line.started.kind, line.seen_at) == ("comeback", clock().timestamp())
