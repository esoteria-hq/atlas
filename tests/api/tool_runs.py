"""Chat runs that call tools, for the tests of one tool: what a run is offered, one call and what
it gave the model and the rep, and what any call gave back."""

import json
import uuid
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from typing import Any

from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog
from atlas.tools.registry import namespace_of
from atlas.tools.step_words import shown_summary
from atlas.tools.toolsets import drives_the_screen
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item, tools_own
from tests.fakes.fake_openai import (
    FakeOpenAI,
    Matcher,
    ToolCall,
    conversation,
    in_session,
    prompt_sent,
)
from tests.fakes.side_calls import is_side_call

type Json = dict[str, Any]


def skill_names(lines: str) -> list[str]:
    """The skill names `- name: what it's for` lines give, in order: a Skill search's matches
    or the prompt's Skills section."""
    return [line[2:].split(":", 1)[0] for line in lines.splitlines() if line.startswith("- ")]


def permitted_capabilities(fake_openai: FakeOpenAI, rpc: Rpc) -> list[str]:
    """All permitted concrete capabilities, including definitions deferred from the first call."""
    fake_openai.reply("Hi.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Hi")
    with closing(connect()) as database:
        return [tool["name"] for tool in frozen_tool_catalog(database, session_id)]


def describe_tools(fake_openai: FakeOpenAI, rpc: Rpc, *names: str) -> dict[str, Json]:
    """Load concrete schemas through discovery rather than expecting them up front."""
    fake_openai.reply(
        *(
            ToolCall("GetDynamicTools", {"namespace": namespace_of(name), "toolName": name})
            for name in names
        )
    )
    fake_openai.reply("Hi.")
    rpc.submit(rpc.call("session.create")["session_id"], "Find these capabilities")
    results = [
        json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output"
    ]
    return {result["name"]: result for result in results}


@dataclass(frozen=True)
class Called:
    """One tool call in a chat run: what the tool gave the model, the rep's step for it, and
    the run's session."""

    result: Json
    step: Json
    session_id: str


def run_tool(fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json) -> Called:
    """A chat run in which the model calls `name` once: a tool that drives the browser or the
    Screen, in the computerUse Subagent the chat waits for, as only one drives them."""
    if name in drives_the_screen():
        return _run_in_computer_use(fake_openai, rpc, name, arguments)
    session_id = rpc.call("session.create")["session_id"]
    # Routed to this chat: another chat's run, woken after these are scripted (a background
    # command's news wakes the chat that started it), would take an unrouted one first.
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"), when=in_session(session_id))
    fake_openai.reply("Done.", when=in_session(session_id))
    rpc.submit(
        session_id, "Perform " + name + " with these requested arguments: " + json.dumps(arguments)
    )
    step = next(step for step in steps(session_id) if step["tool_call_id"] == "call-1")
    if name == "RequestTakeOver":
        result = {
            "message": step["summary"],
            "waiting_for": "the rep to take over, do it, and hand back",
        }
    else:
        result = tools_own(result_item(fake_openai, "call-1"))
    return Called(result, step, session_id)


def steps(session_id: str) -> list[Json]:
    """The steps a session's runs took, oldest first, as the run's Trace keeps them and a chat's
    clients are never sent them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md):
    each call's `tool_call_id`, `name`, whether it was `ok` and its `summary`, the fields
    tool.complete gives."""
    with closing(connect()) as database:
        rows = database.execute(
            "SELECT tool_call_id, tool_name, display_metadata FROM messages"
            " WHERE session_id = ? AND role = 'tool' ORDER BY id",
            (session_id,),
        ).fetchall()
    shown = [(call_id, name, json.loads(display or "{}")) for call_id, name, display in rows]
    return [
        {
            "tool_call_id": call_id,
            "name": name,
            "ok": bool(display.get("ok")),
            "summary": display.get("summary", ""),
        }
        for call_id, name, display in shown
    ]


def in_computer_use(body: Json) -> bool:
    """A computerUse Subagent's request."""
    return prompt_sent(body).startswith("You are Atlas running as the computerUse")


def _run_in_computer_use(fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json) -> Called:
    asked = "Perform " + name + " with these requested arguments: " + json.dumps(arguments)

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    start = {
        "subagent_type": "computerUse",
        "description": "The page",
        "prompt": asked,
        "run_in_background": False,
    }
    fake_openai.reply(ToolCall("Task", start, call_id="start"), when=chat)
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"), when=in_computer_use)
    fake_openai.reply("Status: done", when=in_computer_use)
    fake_openai.fallback_reply("Done.", when=chat)
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, asked)
    *_, child = (task for task in rpc.call("task.list")["tasks"] if task["parent_id"])
    [recorded] = [s for s in child["steps"] if s["call_id"] == "call-1"]
    if name == "RequestTakeOver":
        return Called(
            {
                "message": recorded["summary"],
                "waiting_for": "the rep to take over, do it, and hand back",
            },
            {"name": name, "ok": recorded["status"] == "completed", "summary": recorded["summary"]},
            child["session_id"],
        )
    result = next(
        json.loads(item["output"])
        for body in fake_openai.requests
        if in_computer_use(body)
        for item in conversation(body)
        if item.get("call_id") == "call-1" and item["type"] == "function_call_output"
    )
    # The step's summary as the chat's own step said it: the call's words, not the Task panel's
    # 200-character line.
    said = result.get("message", result.get("error", recorded["summary"]))
    step = {"name": name, "ok": "error" not in result, "summary": shown_summary(str(said))}
    return Called(result, step, child["session_id"])


def tool_output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    """What the call `call_id` gave back to the model, as the run's last request carried it."""
    output = result_item(fake_openai, call_id)
    return json.loads(output["output"])


def script_browser_step(fake_openai: FakeOpenAI, call: ToolCall) -> None:
    """Script one browser step in a waited computerUse Subagent while the own chat keeps its
    private sign-in tools. Follow with the parent's next reply or tool call."""

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "computerUse",
                "description": "The page",
                "prompt": "Perform the requested website step and report its state.",
                "run_in_background": False,
            },
            call_id="delegate-" + (call.call_id or uuid.uuid4().hex),
        ),
        when=chat,
    )
    fake_openai.reply(call, when=in_computer_use)
    fake_openai.reply("Status: done", when=in_computer_use)


def browse(
    fake_openai: FakeOpenAI, rpc: Rpc, asked: str, *calls: ToolCall, report: str = "Status: done"
) -> str:
    """A chat run asked `asked` that hands `calls`, one model step each, to the computerUse
    Subagent it waits for, which then reports `report`; the chat's session."""
    return browse_heard(fake_openai, rpc, asked, *calls, report=report)[0]


def browse_heard(
    fake_openai: FakeOpenAI, rpc: Rpc, asked: str, *calls: ToolCall, report: str = "Status: done"
) -> tuple[str, list[Json]]:
    """`browse`, with every event the chat's session heard until its reply completed."""

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    start = {
        "subagent_type": "computerUse",
        "description": "The page",
        "prompt": asked,
        "run_in_background": False,
    }
    fake_openai.reply(ToolCall("Task", start, call_id="start"), when=chat)
    for call in calls:
        fake_openai.reply(call, when=in_computer_use)
    fake_openai.reply(report, when=in_computer_use)
    fake_openai.fallback_reply("Done.", when=chat)
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(session_id, asked)


def subagent_steps(rpc: Rpc) -> list[Json]:
    """The steps the newest Subagent recorded, oldest first: what the user sees of its work."""
    *_, child = (task for task in rpc.call("task.list")["tasks"] if task["parent_id"])
    return child["steps"]


def once_answered(call_id: str, meanwhile: Callable[[], object]) -> Matcher:
    """Matches the run's request after the call `call_id` answered, doing `meanwhile` (what the
    rep did in their drive in the meantime) as it matches."""

    def answered(body: Json) -> bool:
        if is_side_call(body) or not any(
            item.get("call_id") == call_id and item["type"] == "function_call_output"
            for item in conversation(body)
        ):
            return False
        meanwhile()
        return True

    return answered
