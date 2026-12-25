"""Atlas is taught how to delegate: in its own instructions, in the assigning tool and in each
Subagent's instructions."""

import json

from atlas.harness.delegating_prompt import DELEGATE_NOW, HANDED_OFF
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def _told(body: Json, note: str) -> bool:
    return note in json.dumps(body["input"])


def _read(call_id: str) -> ToolCall:
    return ToolCall("ReadRolodexIndex", {}, call_id=call_id)


def test_past_two_rounds_of_its_own_atlas_is_told_once_to_hand_the_rest_off(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(_read("one"), when=_parent)
    fake_openai.reply(_read("two"), when=_parent)
    fake_openai.reply(_read("three"), when=_parent)
    fake_openai.reply("Here's the table.", when=_parent)

    rpc.submit(rpc.call("session.create")["session_id"], "Review Acme, Globex and Contoso")

    calls = [body for body in fake_openai.requests if _parent(body)]
    told = [_told(body, DELEGATE_NOW) for body in calls]
    assert told == [False, False, True, True]
    assert json.dumps(calls[-1]["input"]).count(DELEGATE_NOW) == 1


def test_send_to_user_acknowledgement_does_not_burn_one_of_the_two_inline_work_rounds(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Checking Gmail."}, call_id="ack"), when=_parent
    )
    fake_openai.reply(
        ToolCall("Skill", {"name": "email-management"}, call_id="skill"), when=_parent
    )
    fake_openai.reply(_read("one"), when=_parent)
    fake_openai.reply(_read("two"), when=_parent)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Done.", "end_turn": True}, call_id="final"),
        when=_parent,
    )

    rpc.submit(rpc.call("session.create")["session_id"], "Check my latest emails")

    calls = [body for body in fake_openai.requests if _parent(body)]
    assert [_told(body, DELEGATE_NOW) for body in calls] == [False, False, False, False, True]
    assert json.dumps(calls[-1]["input"]).count(DELEGATE_NOW) == 1


def test_once_a_subagent_is_doing_the_work_atlas_is_told_not_to_do_it_too(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    start = {"subagent_type": "executor", "description": "Review", "prompt": "Review Acme."}
    fake_openai.reply(_read("one"), when=_parent)
    fake_openai.reply(ToolCall("Task", start), when=_parent)
    fake_openai.reply("I'm on it.", when=_parent)
    answered = Hold()
    fake_openai.reply(answered, "Acme is fine.", when=_child)
    fake_openai.fallback_reply("Acme is fine.", when=_parent)

    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Review Acme")
    answered.release()
    rpc.events_until_complete(session_id=session)

    calls = [body for body in fake_openai.requests if _parent(body)]
    assert [_told(body, HANDED_OFF) for body in calls[:3]] == [False, False, True]
    assert json.dumps(calls[-1]["input"]).count(HANDED_OFF) == 1
    assert not any(_told(body, DELEGATE_NOW) for body in calls)
