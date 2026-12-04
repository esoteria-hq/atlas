"""Sending a deck whose checks failed keeps its explanation in the conversation."""

import json
from contextlib import closing

from atlas.harness.undelivered_reply import UNFINISHED_UNSAID
from atlas.store import published_files
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.api.tool_results import result_item
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call, is_vision_call


def test_a_file_sent_whose_checks_failed_tells_atlas_to_tell_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The builder delivered a slide its look failed, and the chat sent it with no word on what
    # was left: the user saw only the card's "Unfinished" (PR #262's run).
    def attach(_: Json) -> Json:
        with closing(connect()) as database:
            [made] = [f for f in published_files.list_files(database) if f.name == "wins.pptx"]
        return {"type": "attachment", "url": made.id}

    fake_openai.fallback_reply(
        '{"passed": false, "reason": "The table\'s header row is an empty band."}',
        when=is_vision_call,
    )
    deck = {"name": "wins.pptx", "slides": [{"title": "Wins", "body": ["14 new logos"]}]}
    fake_openai.reply(ToolCall("WriteDocument", deck, call_id="write"))
    fake_openai.reply(ToolCall("SendToUser", attach, call_id="send"))
    fake_openai.reply("Done.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make the wins deck")

    sent = json.loads(result_item(fake_openai, "send")["output"])

    assert sent["sent"] is True, sent
    assert "Slide 1: The table's header row is an empty band." in sent["message"]
    assert "tell the user" in sent["message"]


def _a_failed_deck(fake_openai: FakeOpenAI) -> Json:
    """A deck whose look fails its one slide, as WriteDocument writes it."""
    fake_openai.fallback_reply(
        '{"passed": false, "reason": "The table\'s header row is an empty band."}',
        when=is_vision_call,
    )
    return {"name": "wins.pptx", "slides": [{"title": "Wins", "body": ["14 new logos"]}]}


def _attach_the_deck(_: Json) -> Json:
    with closing(connect()) as database:
        [made] = [f for f in published_files.list_files(database) if f.name == "wins.pptx"]
    return {"type": "attachment", "url": made.id}


def _sent(events: list[Json]) -> list[str]:
    return [event["payload"]["content"] for event in events if event["type"] == "message.sent"]


def _chat(body: Json) -> bool:
    return not is_side_call(body)


TOLD = "Slide 1 still has an empty header band on its table. Want me to fix it?"


def test_a_turn_that_ends_after_an_unfinished_deck_is_told_to_say_what_is_left(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Told by the send's result, the chat still ended on the attachment, and the user saw only
    # "Unfinished: its checks failed" (PR #262's third run, 2 of 2).
    deck = _a_failed_deck(fake_openai)
    fake_openai.reply(ToolCall("SendToUser", {"content": "Writing the deck now."}), when=_chat)
    fake_openai.reply(ToolCall("WriteDocument", deck), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", _attach_the_deck), when=_chat)
    fake_openai.reply("", when=_chat)
    fake_openai.reply(ToolCall("SendToUser", {"content": TOLD, "end_turn": True}), when=_chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Make the wins deck")

    calls = [json.dumps(b["input"]) for b in fake_openai.requests if _chat(b)]
    assert [UNFINISHED_UNSAID in call for call in calls] == [False, False, False, False, True]
    assert (
        "Slide 1: The table's header row is an empty band."
        in calls[-1].split(UNFINISHED_UNSAID)[-1]
    )
    assert _sent(events)[-1] == TOLD


def test_an_unfinished_deck_sent_with_end_turn_does_not_end_the_turn(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    deck = _a_failed_deck(fake_openai)

    def attach_and_end(body: Json) -> Json:
        return {**_attach_the_deck(body), "end_turn": True}

    fake_openai.reply(ToolCall("SendToUser", {"content": "Writing the deck now."}), when=_chat)
    fake_openai.reply(ToolCall("WriteDocument", deck), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", attach_and_end, call_id="send"), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", {"content": TOLD, "end_turn": True}), when=_chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Make the wins deck")
    sent = json.loads(result_item(fake_openai, "send")["output"])

    assert "turn" not in sent, sent
    assert _sent(events)[-1] == TOLD


def test_a_turn_that_said_what_is_left_ends_as_it_chose(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    deck = _a_failed_deck(fake_openai)
    fake_openai.reply(ToolCall("SendToUser", {"content": "Writing the deck now."}), when=_chat)
    fake_openai.reply(ToolCall("WriteDocument", deck), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", _attach_the_deck), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", {"content": TOLD}), when=_chat)
    fake_openai.reply("", when=_chat)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Make the wins deck")

    told = [UNFINISHED_UNSAID in json.dumps(b["input"]) for b in fake_openai.requests if _chat(b)]
    assert told == [False] * 5
