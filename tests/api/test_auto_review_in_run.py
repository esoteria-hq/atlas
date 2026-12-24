"""Allow once on the Auto Review card of a tool that runs only inside Atlas's run (a routine
saved, a skill saved, a Subagent's start on a card kept from before starts went unreviewed): what
runs on Allow is Atlas's next turn."""

import json
from contextlib import closing
from dataclasses import replace
from typing import Any

import pytest

from atlas.store import auto_review_blocks
from atlas.store.db import connect
from atlas.tools import declarations
from atlas.tools.registry import AsItRuns, Effects
from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.reviewer import allowed, blocked, review, reviewed
from tests.fakes.side_calls import is_side_call

type Json = dict[str, Any]

REASON = "This starts work the user never asked for."
SKILL = (
    "---\nname: pricing-notes\ndescription: How the user writes pricing notes\n---\n"
    "Lead with the number."
)
HELPER: Json = {
    "subagent_type": "executor",
    "description": "Subagent",
    "prompt": "Find Acme's pricing page",
}
CALLS: dict[str, Json] = {
    "UpdateRoutine": {
        "action": "create",
        "name": "Acme pricing watch",
        "prompt": "Check Acme's pricing page for changes",
        "schedule": "0 9 * * 1",
    },
    "UpdateSkill": {"files": {"SKILL.md": SKILL}},
}


def _is_child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _is_child(body) and not is_side_call(body)


def _retry(tool: str, call_id: str) -> ToolCall:
    return ToolCall(
        tool, {**CALLS[tool], "request_approval": True, "block_reason": REASON}, call_id=call_id
    )


def _carded(fake_openai: FakeOpenAI, rpc: Rpc, tool: str) -> tuple[str, Json]:
    review(
        fake_openai,
        blocked(REASON, "Let Atlas set up its own work"),
        blocked(REASON, "Let Atlas set up its own work"),
    )
    if tool == "UpdateRoutine":
        fake_openai.reply(READ_THE_SKILL, when=_parent)
    fake_openai.reply(ToolCall(tool, CALLS[tool], call_id="call-1"), when=_parent)
    fake_openai.reply(_retry(tool, "call-2"), when=_parent)
    fake_openai.reply("It waits for your Allow.", when=_parent)
    fake_openai.fallback_reply("Done.", when=lambda body: not is_side_call(body))
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Keep an eye on Acme's pricing")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert card["kind"] == "auto_review.action"
    return session_id, card


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    for body in reversed(fake_openai.requests):
        for item in conversation(body):
            if item.get("call_id") == call_id and item["type"] == "function_call_output":
                return json.loads(item["output"])
    raise AssertionError(f"no output for {call_id}")


def _done(tool: str) -> bool:
    if tool != "UpdateRoutine":
        return False
    with closing(connect()) as database:
        return database.execute("SELECT COUNT(*) FROM routines").fetchone()[0] > 0


def _skill_saved(rpc: Rpc) -> bool:
    return any(s["id"] == "personal:pricing-notes" for s in rpc.call("skill.list")["skills"])


def _effect(rpc: Rpc, tool: str) -> bool:
    return _skill_saved(rpc) if tool == "UpdateSkill" else _done(tool)


@pytest.mark.parametrize("decision", ["approve", "always_allow"])
@pytest.mark.parametrize("tool", sorted(CALLS))
def test_allowing_an_in_run_call_carries_the_turn_on_and_the_same_call_runs_unreviewed(
    fake_openai: FakeOpenAI, rpc: Rpc, tool: str, decision: str
) -> None:
    session_id, card = _carded(fake_openai, rpc, tool)
    assert not _effect(rpc, tool)
    fake_openai.reply(ToolCall(tool, CALLS[tool], call_id="call-3"), when=_parent)
    fake_openai.reply("Done: it's set up.", when=_parent)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": decision})
    events = rpc.events_until_complete(session_id=session_id)

    assert "error" not in _output(fake_openai, "call-3")
    assert _effect(rpc, tool)
    assert len(reviewed(fake_openai)) == 2
    assert any(
        e["type"] == "message.complete" and e["payload"]["text"] == "Done: it's set up."
        for e in events
    )
    assert any(
        f"allowed this exact {tool} call" in json.dumps(body) for body in fake_openai.requests
    )
    with closing(connect()) as database:
        block = auto_review_blocks.of_card(database, card["id"])
    assert block is not None and block.decision in ("allowed_once", "always_allowed")


@pytest.mark.parametrize("during_helper_report", [False, True])
def test_allow_once_lasts_the_turn_for_calls_of_the_same_kind(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed, during_helper_report: bool
) -> None:
    session_id, card = _carded(fake_openai, rpc, "UpdateRoutine")
    globex = {**CALLS["UpdateRoutine"], "name": "Globex pricing watch"}
    review(fake_openai, allowed())
    fake_openai.reply(
        ToolCall("UpdateRoutine", CALLS["UpdateRoutine"], call_id="call-3"), when=_parent
    )
    fake_openai.reply(ToolCall("UpdateRoutine", globex, call_id="call-4"), when=_parent)
    child, report = Hold(), Hold()
    if during_helper_report:
        fake_openai.reply(child, "Status: done", when=_is_child)
    fake_openai.reply(
        ToolCall("Task", {**HELPER, "run_in_background": during_helper_report}, call_id="call-5"),
        when=_parent,
    )
    fake_openai.reply("Done.", when=_parent)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    rpc.events_until_complete(session_id=session_id)

    if during_helper_report:
        child.wait_reached()
        fake_openai.reply(report, "The helper finished.", when=_parent)
        child.release()
        report.wait_reached()

    assert "error" not in _output(fake_openai, "call-3")
    assert "error" not in _output(fake_openai, "call-4")
    assert "error" not in _output(fake_openai, "call-5")
    assert [_proposed(body)["tool"] for body in reviewed(fake_openai)] == [
        "UpdateRoutine",
        "UpdateRoutine",
    ]
    with closing(connect()) as database:
        names = {row[0] for row in database.execute("SELECT name FROM routines")}
    assert {"Acme pricing watch", "Globex pricing watch"} <= names

    initech = {**CALLS["UpdateRoutine"], "name": "Initech pricing watch"}
    fake_openai.reply(READ_THE_SKILL, when=_parent)
    fake_openai.reply(ToolCall("UpdateRoutine", initech, call_id="call-6"), when=_parent)
    fake_openai.reply("Set up.", when=_parent)
    if during_helper_report:
        submitted = correct_while_held(rpc, session_id, "And one for Initech", report, handed)
        assert submitted["status"] == "redirected"
        rpc.events_until_complete(session_id=session_id)
    else:
        rpc.submit(session_id, "And one for Initech")

    assert "error" not in _output(fake_openai, "call-6")
    assert [_proposed(body)["arguments"]["name"] for body in reviewed(fake_openai)[2:]] == [
        "Initech pricing watch"
    ]


def test_deny_carries_the_turn_on_with_the_call_refused(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id, card = _carded(fake_openai, rpc, "UpdateRoutine")
    fake_openai.reply(
        ToolCall("UpdateRoutine", CALLS["UpdateRoutine"], call_id="call-3"), when=_parent
    )
    fake_openai.reply("You denied it, so I'll leave it.", when=_parent)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "dismiss"})
    rpc.events_until_complete(session_id=session_id)

    assert _output(fake_openai, "call-3")["category"] == "denied"
    assert not _done("UpdateRoutine")
    assert len(reviewed(fake_openai)) == 2


def test_allow_on_a_start_card_kept_from_before_starts_went_unreviewed_starts_the_subagent(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    task = declarations.declared_now("Task")
    assert task is not None
    with monkeypatch.context() as before:
        reviewed_start = replace(
            task,
            governance=replace(
                task.governance, effects=Effects(auto_review=AsItRuns("launches a Subagent"))
            ),
        )
        before.setitem(declarations._TOOLS, "Task", reviewed_start)  # pyright: ignore[reportPrivateUsage] - the card a start made before starts went unreviewed
        review(fake_openai, blocked(REASON, None), blocked(REASON, None))
        fake_openai.reply(ToolCall("Task", HELPER, call_id="call-1"), when=_parent)
        retry = {**HELPER, "request_approval": True, "block_reason": REASON}
        fake_openai.reply(ToolCall("Task", retry, call_id="call-2"), when=_parent)
        fake_openai.reply("It waits for your Allow.", when=_parent)
        fake_openai.fallback_reply("Done.", when=lambda body: not is_side_call(body))
        session_id = rpc.call("session.create")["session_id"]
        events = rpc.submit(session_id, "Find Acme's pricing page")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert card["kind"] == "auto_review.action"
    assert not _started()
    fake_openai.reply(ToolCall("Task", HELPER, call_id="call-3"), when=_parent)
    fake_openai.reply("Started on it.", when=_parent)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    rpc.events_until_complete(session_id=session_id)

    assert "error" not in _output(fake_openai, "call-3")
    assert _started()
    assert len(reviewed(fake_openai)) == 2
    with closing(connect()) as database:
        block = auto_review_blocks.of_card(database, card["id"])
    assert block is not None and (block.tool, block.decision) == ("Task", "allowed_once")


def _started() -> bool:
    with closing(connect()) as database:
        query = "SELECT COUNT(*) FROM tasks WHERE parent_id IS NOT NULL"
        return database.execute(query).fetchone()[0] > 0


def _proposed(body: Json) -> Json:
    [item] = body["input"]
    content = item["content"]
    text = content if isinstance(content, str) else "".join(part["text"] for part in content)
    held = (
        text.split("<proposed_tool_call", 1)[1].split(">", 1)[1].split("</proposed_tool_call>")[0]
    )
    return json.loads(held)
