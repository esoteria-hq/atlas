"""A draft a Comeback made notifies as its card does, an approval's notice, and as Atlas writing
first it waits for the user's hours (`writing_first.hours`)
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

from datetime import time

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.config_proactivity import Hours, WritingFirst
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
    return MovableClock(at(6))


def test_a_comebacks_draft_notifies_as_its_card_once_the_users_hours_open(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    config.save_writing_first(WritingFirst(hours=Hours(start=time(9), end=time(20))))
    connect_google(rpc, browser, fake_google, "sam@acmecloud.com", name="Sam Patel")
    session, item = chat_with_item(fake_openai, rpc, at(7).timestamp())
    fake_openai.reply(ToolCall("email_send", DRAFT, call_id="call-harbour"), when=is_comeback)
    fake_openai.reply("", when=is_comeback)

    clock.now = at(7, 5)
    wait_until(lambda: ended(item))
    [card] = [c for c in rpc.call("approval.list")["cards"] if c["session_id"] == session]

    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    clock.now = at(9, 1)
    [notice] = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert (notice["kind"], notice["session_id"]) == ("approval", session)
    [after] = [c for c in rpc.call("approval.list")["cards"] if c["id"] == card["id"]]
    assert after["status"] == "pending"
