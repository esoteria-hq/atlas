"""A chat turn the user opened is reminded, as Grok Bot reminds it, to acknowledge them before it
works and to send an update after several calls of silence; the answer then goes through
SendToUser, not the unsent-answer fallback
(docs/adr/2026-11-04-a-silent-turn-is-reminded-to-send-as-grok-bot-does.md)."""

import json
from contextlib import closing

from atlas.harness.silence_reminders import DELEGATING_SEND_TO_USER_SILENCE, START_OF_TURN_ACK
from atlas.harness.speaking import UNSENT_ANSWER
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call


def _chat(body: Json) -> bool:
    return not is_side_call(body)


def _told(body: Json, reminder: str) -> bool:
    return reminder in json.dumps(body["input"], ensure_ascii=False)


def _search(call_id: str) -> ToolCall:
    return ToolCall("SearchRolodex", {"query": f"Acme {call_id}"}, call_id=call_id)


def _sent(events: list[Json]) -> list[str]:
    return [event["payload"]["content"] for event in events if event["type"] == "message.sent"]


def _unsent_answers() -> int:
    with closing(connect()) as database:
        return database.execute(
            "SELECT COUNT(*) FROM run_marks WHERE name=?", (UNSENT_ANSWER,)
        ).fetchone()[0]


def test_a_turn_opened_with_calls_and_no_acknowledgement_is_told_to_acknowledge(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(_search("one"), when=_chat)
    fake_openai.reply(_search("two"), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", {"content": "Checking Acme now."}), when=_chat)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Acme is on track.", "end_turn": True}), when=_chat
    )

    events = rpc.submit(rpc.call("session.create")["session_id"], "How is Acme doing?")

    calls = [body for body in fake_openai.requests if _chat(body)]
    # Told on the second call's result, which every later call still carries, once.
    assert [_told(body, START_OF_TURN_ACK) for body in calls] == [False, False, True, True]
    assert json.dumps(calls[-1]["input"], ensure_ascii=False).count(START_OF_TURN_ACK) == 1
    assert _sent(events) == ["Checking Acme now.", "Acme is on track."]
    assert _unsent_answers() == 0


def test_seven_calls_after_the_acknowledgement_bring_one_update_reminder(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(ToolCall("SendToUser", {"content": "Looking into it."}), when=_chat)
    for number in range(7):
        fake_openai.reply(_search(f"look-{number}"), when=_chat)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "All five are checked.", "end_turn": True}), when=_chat
    )

    rpc.submit(rpc.call("session.create")["session_id"], "Check my five deals.")

    calls = [body for body in fake_openai.requests if _chat(body)]
    told = [_told(body, DELEGATING_SEND_TO_USER_SILENCE) for body in calls]
    assert told == [False] * 8 + [True]
    assert not any(_told(body, START_OF_TURN_ACK) for body in calls)


def test_a_turn_that_acknowledges_first_and_answers_soon_is_never_reminded(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(ToolCall("SendToUser", {"content": "Checking."}), when=_chat)
    fake_openai.reply(_search("one"), when=_chat)
    fake_openai.reply(_search("two"), when=_chat)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Acme is fine.", "end_turn": True}), when=_chat
    )

    rpc.submit(rpc.call("session.create")["session_id"], "How is Acme doing?")

    calls = [body for body in fake_openai.requests if _chat(body)]
    for reminder in (START_OF_TURN_ACK, DELEGATING_SEND_TO_USER_SILENCE):
        assert not any(_told(body, reminder) for body in calls)
