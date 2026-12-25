"""Atlas reacts to one of the user's messages with an emoji, a tapback."""

import json
import re
from contextlib import closing

from atlas.store.db import connect
from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation


def react(address: str, emoji: str = "👍", **more: object) -> ToolCall:
    return ToolCall("ReactToMessage", {"message_address": address, "emoji": emoji, **more})


def next_message_id() -> int:
    with closing(connect()) as database:
        return database.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM messages").fetchone()[0]


def reactions(events: list[Json]) -> list[Json]:
    return [event["payload"] for event in events if event["type"] == "message.reaction"]


def rep_messages(rpc: Rpc, session: str) -> list[Json]:
    history = rpc.call("session.history", {"session_id": session})["messages"]
    return [message for message in history if message["role"] == "rep"]


def test_a_reaction_with_end_turn_is_the_whole_reply_and_shows_on_the_users_message(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    message_id = next_message_id()
    fake_openai.reply(react(f"t{message_id}u", "❤️", end_turn=True))

    events = rpc.submit(session, "Thanks!")

    assert reactions(events) == [{"message_id": message_id, "emoji": "❤️"}]
    assert not [event for event in events if event["type"] == "message.sent"]
    assert len(fake_openai.requests) == 1
    [rep] = rep_messages(rpc, session)
    assert rep["reaction"] == "❤️"


def test_reacting_again_with_the_same_emoji_takes_it_off_and_the_turn_goes_on(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    first = next_message_id()
    fake_openai.reply(react(f"t{first}u", "🎉", end_turn=True))
    rpc.submit(session, "Booked the demo")
    fake_openai.reply(
        ToolCall(
            "ReactToMessage",
            {"message_address": f"t{first}u", "emoji": "🎉", "end_turn": True},
            call_id="off",
        )
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "Want to rebook?", "end_turn": True}))

    events = rpc.submit(session, "Oops, it was cancelled")

    assert reactions(events) == [{"message_id": first, "emoji": None}]
    assert [rep["reaction"] for rep in rep_messages(rpc, session)] == [None, None]
    [sent] = [event["payload"] for event in events if event["type"] == "message.sent"]
    assert sent["content"] == "Want to rebook?"
    [result] = [
        item
        for item in conversation(fake_openai.requests[-1])
        if item.get("call_id") == "off" and "output" in item
    ]
    assert "doesn't end your turn" in json.loads(result["output"])["message"]


def test_a_reaction_on_a_message_sent_while_atlas_worked_shows_on_it(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    hold = Hold()
    fake_openai.reply(hold, "Checking Acme now.")
    fake_openai.reply(ToolCall("ReactToMessage", _react_to_the_newest))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Check Acme"})
    hold.wait_reached()

    correction = correct_while_held(rpc, session, "Thanks!", hold, handed)
    events = rpc.events_until_complete(session_id=session)

    assert reactions(events) == [{"message_id": correction["message_id"], "emoji": "❤️"}]
    history = rpc.call("session.history", {"session_id": session})["messages"]
    [part] = [part for part in history[-1]["parts"] if part["kind"] == "correction"]
    assert (part["message_id"], part["reaction"]) == (correction["message_id"], "❤️")


def _react_to_the_newest(body: Json) -> Json:
    addresses = re.findall(r"\[(t\d+u)\]", json.dumps(body["input"]))
    return {"message_address": addresses[-1], "emoji": "❤️", "end_turn": True}


def test_a_reaction_on_atlas_own_message_is_refused(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(ToolCall("SendToUser", {"content": "Done.", "end_turn": True}))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Book it")
    [_, reply] = rpc.call("session.history", {"session_id": session})["messages"]
    mine = ToolCall(
        "ReactToMessage", {"message_address": f"t{reply['id']}u", "emoji": "👍"}, call_id="mine"
    )
    fake_openai.reply(mine)
    fake_openai.reply(ToolCall("SendToUser", {"content": "Glad it works.", "end_turn": True}))

    events = rpc.submit(session, "Great")

    assert reactions(events) == []
    [result] = [
        item
        for item in conversation(fake_openai.requests[-1])
        if item.get("call_id") == "mine" and "output" in item
    ]
    assert "never to one of your own sends" in json.loads(result["output"])["error"]
