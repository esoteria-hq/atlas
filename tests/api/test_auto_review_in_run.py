"""Allow once on the Auto Review card of a tool that runs only inside Atlas's run (a Subagent
launch, a routine saved, a skill saved), done Grok's way (.scratch/approvals-auto-review/issues/08):
what runs on Allow is Atlas's next turn. The turn that made the card waits on it; Allow once (or
Always allow) carries that work on, told the user allowed the exact call and to make it again
now, and that identical call then runs without another review. Allow once lasts the turn: later
calls of the same tool, account and kind of effect go unreviewed until the user's next message,
while any other call is still reviewed; Deny carries the work on with the call refused."""

import json
from contextlib import closing
from typing import Any

import pytest

from atlas.store import auto_review_blocks
from atlas.store.db import connect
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
CALLS: dict[str, Json] = {
    "Task": {
        "subagent_type": "executor",
        "description": "Subagent",
        "prompt": "Find Acme's pricing page",
    },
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
    """A request of Atlas's own run, not its Subagent's or a call beside the run."""
    return not _is_child(body) and not is_side_call(body)


def _retry(tool: str, call_id: str) -> ToolCall:
    return ToolCall(
        tool, {**CALLS[tool], "request_approval": True, "block_reason": REASON}, call_id=call_id
    )


def _carded(fake_openai: FakeOpenAI, rpc: Rpc, tool: str) -> tuple[str, Json]:
    """A chat turn whose `tool` call Auto Review blocks and whose retry makes the Auto Review
    card: the session and the card."""
    review(fake_openai, blocked(REASON, "Let Atlas set up its own work"))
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
    """Whether the call's effect exists: the Subagent, the routine, the skill."""
    with closing(connect()) as database:
        if tool == "Task":
            query = "SELECT COUNT(*) FROM tasks WHERE parent_id IS NOT NULL"
        elif tool == "UpdateRoutine":
            query = "SELECT COUNT(*) FROM routines"
        else:
            return False
        return database.execute(query).fetchone()[0] > 0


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
    assert len(reviewed(fake_openai)) == 1
    assert any(
        e["type"] == "message.complete" and e["payload"]["text"] == "Done: it's set up."
        for e in events
    )
    # The turn carried on told the user allowed exactly that call.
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
    """Grok's "Allow lasts for this turn": once the user allowed one routine save, the turn's
    other routine saves go without review; another kind of call is still reviewed, and the
    user's next message ends the allowance, including during a helper's report continuation."""
    session_id, card = _carded(fake_openai, rpc, "UpdateRoutine")
    globex = {**CALLS["UpdateRoutine"], "name": "Globex pricing watch"}
    review(fake_openai, allowed(), allowed())
    fake_openai.reply(
        ToolCall("UpdateRoutine", CALLS["UpdateRoutine"], call_id="call-3"), when=_parent
    )
    fake_openai.reply(ToolCall("UpdateRoutine", globex, call_id="call-4"), when=_parent)
    child, report = Hold(), Hold()
    if during_helper_report:
        fake_openai.reply(child, "Status: done", when=_is_child)
    fake_openai.reply(
        ToolCall(
            "Task",
            {**CALLS["Task"], "run_in_background": during_helper_report},
            call_id="call-5",
        ),
        when=_parent,
    )
    fake_openai.reply("Done.", when=_parent)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    rpc.events_until_complete(session_id=session_id)

    if during_helper_report:
        # The first completion leaves the background helper's report still to come. Hold that
        # continuation so the next user message deterministically corrects the existing task.
        child.wait_reached()
        fake_openai.reply(report, "The helper finished.", when=_parent)
        child.release()
        report.wait_reached()

    assert "error" not in _output(fake_openai, "call-3")
    assert "error" not in _output(fake_openai, "call-4")
    assert [_proposed(body)["tool"] for body in reviewed(fake_openai)] == [
        "UpdateRoutine",
        "Task",
    ]
    with closing(connect()) as database:
        names = {row[0] for row in database.execute("SELECT name FROM routines")}
    assert {"Acme pricing watch", "Globex pricing watch"} <= names

    initech = {**CALLS["UpdateRoutine"], "name": "Initech pricing watch"}
    fake_openai.reply(READ_THE_SKILL, when=_parent)
    fake_openai.reply(ToolCall("UpdateRoutine", initech, call_id="call-6"), when=_parent)
    fake_openai.reply("Set up.", when=_parent)
    if during_helper_report:
        # The report's call finishes first; the run then reads the message before its next.
        submitted = correct_while_held(rpc, session_id, "And one for Initech", report, handed)
        assert submitted["status"] == "steered"
        rpc.events_until_complete(session_id=session_id)
    else:
        rpc.submit(session_id, "And one for Initech")

    assert "error" not in _output(fake_openai, "call-6")
    assert [_proposed(body)["arguments"]["name"] for body in reviewed(fake_openai)[2:]] == [
        "Initech pricing watch"
    ]


def test_deny_carries_the_turn_on_with_the_call_refused(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id, card = _carded(fake_openai, rpc, "Task")
    fake_openai.reply(ToolCall("Task", CALLS["Task"], call_id="call-3"), when=_parent)
    fake_openai.reply("You denied it, so I'll leave it.", when=_parent)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "dismiss"})
    rpc.events_until_complete(session_id=session_id)

    assert _output(fake_openai, "call-3")["category"] == "denied"
    assert not _done("Task")
    assert len(reviewed(fake_openai)) == 1


def _proposed(body: Json) -> Json:
    [item] = body["input"]
    content = item["content"]
    text = content if isinstance(content, str) else "".join(part["text"] for part in content)
    held = (
        text.split("<proposed_tool_call", 1)[1].split(">", 1)[1].split("</proposed_tool_call>")[0]
    )
    return json.loads(held)
