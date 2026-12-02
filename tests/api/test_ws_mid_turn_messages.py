"""Anything the user sends while Atlas works joins the turn, as Grok Bot's queue does: words and
files alike, each message on its own, all of them read by the running turn in the order sent."""

import json
import threading
import time
from collections.abc import Callable
from typing import Any

import pytest

from atlas import pictures
from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.message_uploads import PIXEL, upload
from tests.api.rpc import Json, Rpc
from tests.api.slow_steps import slow_step
from tests.api.tool_results import result_item
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


def send(content: str, **more: object) -> ToolCall:
    return ToolCall("SendToUser", {"content": content, **more})


def user_words(request: Json) -> list[str]:
    """Each user message the model read, as its text (a message with pictures carries parts)."""
    said: list[str] = []
    for item in conversation(request):
        if item.get("role") != "user":
            continue
        content: Any = item["content"]
        if isinstance(content, str):
            said.append(content)
        else:
            said.append(" ".join(part.get("text", "") for part in content))
    return said


def test_a_message_with_a_file_sent_while_atlas_works_reaches_its_next_step_and_is_read(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    hold = Hold()
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}), hold)
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    hold.wait_reached()
    notes = upload(rpc, session, "notes.txt", b"Acme renews in March.", "text/plain")
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": notes}, call_id="read-1"))
    fake_openai.reply(send("March, per your notes.", end_turn=True))

    answer = correct_while_held(rpc, session, "Here are my notes", hold, handed, file_ids=[notes])
    events = rpc.events_until_complete(session_id=session)

    assert answer["status"] == "steered"
    told = conversation(fake_openai.requests[1])[-1]
    assert told["role"] == "user" and "Here are my notes" in told["content"]
    assert notes in told["content"] and "notes.txt" in told["content"]
    read = json.loads(result_item(fake_openai, "read-1")["output"])
    assert (read["name"], read["text"]) == ("notes.txt", "Acme renews in March.")
    assert [event["type"] for event in events].count("message.complete") == 1
    history = rpc.call("session.history", {"session_id": session})["messages"]
    [correction] = [part for part in history[-1]["parts"] if part["kind"] == "correction"]
    assert correction["message_id"] == answer["message_id"]
    assert correction["files"] == [
        {"id": notes, "name": "notes.txt", "media_type": "text/plain", "size": 21}
    ]


def test_three_quick_messages_mid_turn_all_reach_it_in_the_order_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    sent = ["Look at this card", "Then Globex", "And Initech"]

    def read_all(body: Json) -> bool:
        words = " ".join(user_words(body))
        return all(text in words for text in sent)

    # The turn's call waits mid-reply until the run has all three; nothing cuts it short, so it
    # finishes and the run reads the three before its next call.
    waiting = Hold()
    fake_openai.fallback_reply(
        "Looking ",
        waiting,
        "at what's new.",
        when=lambda body: not is_side_call(body) and not read_all(body),
    )
    fake_openai.reply(send("The card, Globex, then Initech.", end_turn=True), when=read_all)
    session = rpc.call("session.create")["session_id"]
    card = upload(rpc, session, "card.png", PIXEL, "image/png", chunk=32)
    rpc.call("prompt.submit", {"session_id": session, "text": "What's new?"})
    waiting.wait_reached()

    # The first carries a picture, which takes the engine longest to prepare.
    before = handed.count
    ids = [
        rpc.send("prompt.submit", {"session_id": session, "text": sent[0], "file_ids": [card]}),
        rpc.send("prompt.submit", {"session_id": session, "text": sent[1]}),
        rpc.send("prompt.submit", {"session_id": session, "text": sent[2]}),
    ]
    assert handed.wait_for(before + 3), "the run was never handed all three messages"
    waiting.release()
    answers = [rpc.answer(request) for request in ids]
    events = rpc.events_until_complete(session_id=session)

    assert [answer["status"] for answer in answers] == ["steered"] * 3
    stored = [answer["message_id"] for answer in answers]
    assert stored == sorted(stored)
    said = user_words(fake_openai.requests[-1])
    assert [next(i for i, words in enumerate(said) if text in words) for text in sent] == [
        len(said) - 3,
        len(said) - 2,
        len(said) - 1,
    ]
    assert card in said[-3]
    # The call the three waited for finished, and the model reads its words.
    told = [
        (item.get("role"), item.get("content")) for item in conversation(fake_openai.requests[-1])
    ]
    assert ("assistant", "Looking at what's new.") in told
    assert [event["type"] for event in events].count("message.complete") == 1
    history = rpc.call("session.history", {"session_id": session})["messages"]
    corrections = [part for part in history[-1]["parts"] if part["kind"] == "correction"]
    assert [part["text"] for part in corrections] == sent
    assert [[file["id"] for file in part["files"]] for part in corrections] == [[card], [], []]


def test_a_message_still_preparing_its_picture_as_the_turn_ends_starts_the_next_turn_in_order(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch, handed: Handed
) -> None:
    def reads(text: str) -> Callable[[Json], bool]:
        return lambda body: any(text in words for words in user_words(body))

    hold = Hold()
    fake_openai.reply(hold, send("Acme renews in March.", end_turn=True))
    # The next turn's call waits mid-reply until the run has the later message, then finishes, and
    # the run reads the later message before its next call.
    waiting = Hold()
    fake_openai.fallback_reply(
        "Looking ",
        waiting,
        "at the card.",
        when=lambda body: reads("Look at this card")(body) and not reads("And Globex?")(body),
    )
    fake_openai.reply(send("Globex renews in May.", end_turn=True), when=reads("And Globex?"))
    session = rpc.call("session.create")["session_id"]
    card = upload(rpc, session, "card.png", PIXEL, "image/png")
    preparing, prepare = threading.Event(), threading.Event()
    ready = pictures.for_model

    def slowly(content: bytes | str) -> pictures.Picture:
        preparing.set()
        prepare.wait(HANG_GUARD)
        return ready(content)

    monkeypatch.setattr(pictures, "for_model", slowly)
    rpc.call("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    hold.wait_reached()
    first = rpc.send(
        "prompt.submit", {"session_id": session, "text": "Look at this card", "file_ids": [card]}
    )
    assert preparing.wait(HANG_GUARD)
    hold.release()
    rpc.events_until_complete(session_id=session)
    while rpc.call("session.resume", {"session_id": session})["running"]:
        time.sleep(0.01)

    before = handed.count
    second = rpc.send("prompt.submit", {"session_id": session, "text": "And Globex?"})
    prepare.set()

    # The turn ended before it read the first: it starts the next turn, which the later joins.
    started = rpc.answer(first)
    assert handed.wait_for(before + 1), "the next turn was never handed the later message"
    waiting.release()
    joined = rpc.answer(second)
    events = rpc.events_until_complete(session_id=session)

    assert started["status"] == "streaming"
    assert joined["status"] == "steered"
    said = user_words(fake_openai.requests[-1])
    sent_in_order = ["When does Acme renew?", "Look at this card", "And Globex?"]
    found = [next(i for i, words in enumerate(said) if text in words) for text in sent_in_order]
    assert found == sorted(found)
    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "Globex renews in May."
    ]
    history = rpc.call("session.history", {"session_id": session})["messages"]
    assert [m["text"] for m in history if m["role"] == "rep"] == sent_in_order[:2]


def test_words_answering_a_message_taken_after_an_end_turn_send_reach_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    step, reviewing = slow_step(fake_openai)
    fake_openai.reply(step, send("Acme renews in March.", end_turn=True))
    fake_openai.reply("Globex renews in May.")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    reviewing.wait_reached()

    asked = rpc.send("prompt.submit", {"session_id": session, "text": "And Globex?"})
    reviewing.release()
    answer = rpc.answer(asked)
    events = rpc.events_until_complete(session_id=session)

    assert answer["status"] == "steered"
    said = [e["payload"]["content"] for e in events if e["type"] == "message.sent"]
    assert said == ["Acme renews in March.", "Globex renews in May."]
    history = rpc.call("session.history", {"session_id": session})["messages"]
    assert [p.get("content") for p in history[-1]["parts"] if p["kind"] == "message"] == said


def test_a_message_sent_while_atlas_works_is_acknowledged_first_then_the_work_carries_on(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    # v2's "How a turn works": a ping while Atlas works opens with a short SendToUser.
    hold = Hold()
    fake_openai.reply(
        send("Checking Acme now."), ToolCall("SearchPastChats", {"query": "Acme"}), hold
    )
    fake_openai.reply(
        send("Got it, adding Globex."), ToolCall("SearchPastChats", {"query": "Globex"})
    )
    fake_openai.reply(send("Acme renews in March and Globex in May.", end_turn=True))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    hold.wait_reached()

    # Sent while the model's call is still held: the run takes it once that call and its search
    # have finished.
    answer = correct_while_held(rpc, session, "Check Globex too", hold, handed)
    events = rpc.events_until_complete(session_id=session)

    assert answer["status"] == "steered"
    told = conversation(fake_openai.requests[1])[-1]
    assert told["role"] == "user" and "Check Globex too" in told["content"]
    shown = [
        (event["type"], event["payload"].get("content"))
        for event in events
        if event["type"] in {"message.sent", "message.complete"}
    ]
    # The acknowledgement goes out first, then the work it names, then the answer.
    assert shown[-3:] == [
        ("message.sent", "Got it, adding Globex."),
        ("message.sent", "Acme renews in March and Globex in May."),
        ("message.complete", None),
    ]
    assert len(fake_openai.requests) == 3
    history = rpc.call("session.history", {"session_id": session})["messages"]
    [correction] = [part for part in history[-1]["parts"] if part["kind"] == "correction"]
    assert correction["message_id"] == answer["message_id"]
