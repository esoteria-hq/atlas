"""A Comeback that sends a message raises one notification, reading its words, that opens its chat
and no card; none while that chat is open on screen, or once the user switched notifications off;
the message stays in the chat's history
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.config import WritingFirst
from tests.api.comeback_chats import at, chat_with_item, ended, is_comeback, says, wait_until
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

WORDS = "The Harbour dropped to €180 a night. Want me to book it?"


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def test_a_comeback_that_spoke_notifies_once_opening_its_chat(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(says(WORDS), when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    [notice] = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert (notice["kind"], notice["heading"], notice["session_id"]) == ("message", WORDS, session)
    assert (notice["card_id"], notice["execution_id"]) == (None, None)
    rpc.call("notification.ack", {"device_id": "mac", "ids": [notice["id"]]})
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []


def test_none_while_the_chat_is_open_on_screen(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(says(WORDS), when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    viewing = {"device_id": "mac", "viewing_session_id": session}
    assert rpc.call("notification.claim", viewing)["notifications"] == []
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []


def test_none_once_the_user_switched_notifications_off(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """ "Stop pinging me" takes the day's number to none."""
    config.save_rep_timezone("UTC")
    config.save_writing_first(WritingFirst(notifications_a_day=0))
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(says(WORDS), when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    shown = rpc.call("session.history", {"session_id": session})["messages"]
    assert (shown[-1]["role"], shown[-1]["text"]) == ("atlas", WORDS)


def test_after_a_reload_the_message_is_in_the_chats_history_once(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(says(WORDS), when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    with client.websocket_connect("/ws") as socket:
        shown = Rpc(socket).call("session.history", {"session_id": session})["messages"]
    assert [(m["role"], m["text"]) for m in shown if m["text"] == WORDS] == [("atlas", WORDS)]
    assert shown[-1]["text"] == WORDS
