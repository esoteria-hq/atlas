"""Delegated Atlas work uses durable child tasks without a cloud computer."""

import json
import time
from pathlib import Path

import pytest

from tests.api.memory_calls import entries_on_disk
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent, task_note
from tests.waits import HANG_GUARD

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


def test_general_child_works_without_polling_then_returns_its_result(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    child = Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Subagent",
                "prompt": "Analyze renewal terms",
            },
        )
    )
    fake_openai.reply("Handed off.")
    fake_openai.reply(
        child, "Renewal is annual.", when=lambda body: "Your assignment:" in prompt_sent(body)
    )
    fake_openai.reply("The child found an annual renewal.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Delegate renewal analysis and report its findings")
    assert events[-1]["payload"]["status"] == "complete"
    assert rpc.call("session.resume", {"session_id": session})["running"] is False
    child.wait_reached()
    listed = rpc.call("task.list")["tasks"]
    parent = next(t for t in listed if t["session_id"] == session)
    delegated = next(t for t in listed if t["parent_id"] == parent["id"])
    assert parent["status"] == "waiting"
    assert parent["wait_reason"] == "children"
    assert delegated["status"] == "running"
    calls = len(fake_openai.requests)
    time.sleep(0.2)
    assert len(fake_openai.requests) == calls
    child.release()
    rpc.events_until_complete()
    listed = rpc.call("task.list")["tasks"]
    assert next(t for t in listed if t["id"] == delegated["id"])["result"] == "Renewal is annual."
    assert next(t for t in listed if t["id"] == parent["id"])["status"] == "completed"
    child_request = next(r for r in fake_openai.requests if "Your assignment:" in prompt_sent(r))
    # An executor gets its type's work tools, never the browser, memory or more Subagents.
    names = {tool["name"] for tool in child_request["tools"]}
    assert "ReadEmailThread" in names
    assert not names & {"ClickElement", "UpdateMemory", "AskUserQuestion", "Task", "routine"}
    assert "Renewal is annual." in task_note(fake_openai.requests[-1])


@pytest.mark.parametrize(
    ("switched_on", "mac"), [(None, False), ((), False), (("mac_commands",), True)]
)
def test_a_subagent_gets_the_command_tools_only_with_a_computer_to_run_them(
    fake_openai: FakeOpenAI, rpc: Rpc, switched_on: tuple[str, ...] | None, mac: bool
) -> None:
    # Issue 74: with no cloud computer and no Mac, knowledgeWork helpers still made a failing Shell
    # call first. Shell (and AwaitShell) go to a helper only where a command can run.
    from contextlib import closing

    from atlas.store import devices
    from atlas.store.db import connect

    if switched_on is not None:
        with closing(connect()) as database:
            devices.seen(
                database,
                "mac-1",
                name="Studio Mac",
                platform="macos",
                connectors=switched_on,
                now=time.time(),
            )
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "knowledgeWork", "description": "Doc", "prompt": "Write the doc"},
        )
    )
    fake_openai.reply("Handed off.")
    fake_openai.reply("Done.", when=lambda body: "Your assignment:" in prompt_sent(body))
    fake_openai.reply("The doc is done.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Have a helper write the doc")
    deadline = time.monotonic() + HANG_GUARD
    while not (
        children := [r for r in fake_openai.requests if "Your assignment:" in prompt_sent(r)]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.05)

    child = children[0]
    names = {tool["name"] for tool in child["tools"]}
    assert ("Shell" in names) is mac
    if not mac:
        assert "AwaitShell" not in names
        assert "machineId" not in prompt_sent(child)


def test_parent_stop_stops_its_child_and_does_not_restart_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    child = Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Analyze renewal"},
        )
    )
    fake_openai.reply("Handed off.")
    fake_openai.reply(
        child, "Late finding", when=lambda body: "Your assignment:" in prompt_sent(body)
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Delegate renewal analysis")
    child.wait_reached()
    parent = next(t for t in rpc.call("task.list")["tasks"] if t["session_id"] == session)
    assert rpc.call("task.stop", {"task_id": parent["id"]})["accepted"]
    time.sleep(0.2)
    listed = rpc.call("task.list")["tasks"]
    assert all(t["status"] == "stopped" and t["stop_requested"] for t in listed)
    calls = len(fake_openai.requests)
    child.release()
    time.sleep(0.2)
    assert len(fake_openai.requests) == calls


@pytest.mark.usefixtures("helpers_hand_over")
def test_delegated_login_wait_is_visible_and_hand_back_resumes_the_child(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.api.cloud_computers import name_cloud_computer

    name_cloud_computer()
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "computerUse",
                "description": "Subagent",
                "prompt": "Read the signed-in account",
            },
        )
    )
    fake_openai.reply("Handed off.")
    fake_openai.reply(
        ToolCall("RequestTakeOver", {"reason": "Sign in to read your account"}),
        when=lambda r: "Your assignment:" in prompt_sent(r),
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Delegate reading my account")
    children = []
    listing = []
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        children = [t for t in rpc.call("task.list")["tasks"] if t["parent_id"]]
        if children and children[0]["status"] == "waiting":
            break
        time.sleep(0.05)
    child = children[0]
    assert child["wait_reason"] == "sign-in"
    fake_openai.reply("Account read.", when=lambda r: "Your assignment:" in prompt_sent(r))
    fake_openai.reply("The child read your account.")
    rpc.call("screen.hand_back", {"session_id": child["session_id"], "continue_session": True})
    rpc.events_until_complete()
    listing = rpc.call("task.list")["tasks"]
    assert all(t["status"] == "completed" for t in listing)
    child_requests = [r for r in fake_openai.requests if "Your assignment:" in prompt_sent(r)]
    assert f"Hand back returned control for task {child['id']}." in task_note(child_requests[-1])


@pytest.mark.usefixtures("helpers_hand_over")
def test_parent_sees_why_delegated_research_is_waiting(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    from tests.api.cloud_computers import name_cloud_computer

    name_cloud_computer()
    parent_hold = Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "computerUse",
                "description": "Subagent",
                "prompt": "Research the vendor's public prices",
            },
        )
    )
    fake_openai.reply(parent_hold, ToolCall("CheckSubagent"))
    fake_openai.reply(
        ToolCall("RequestTakeOver", {"reason": "The vendor requires a human verification"}),
        when=lambda r: "Your assignment:" in prompt_sent(r),
    )
    fake_openai.reply("The vendor research is waiting on human verification.")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Delegate public vendor research"})
    parent_hold.wait_reached()
    children = []
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        children = [t for t in rpc.call("task.list")["tasks"] if t["parent_id"]]
        if children and children[0]["wait_reason"] == "sign-in":
            break
        time.sleep(0.05)
    assert children[0]["wait_reason"] == "sign-in"
    parent_hold.release()
    rpc.events_until_complete(session_id=session)

    # The parent reads why in its CheckSubagent step's own result.
    [status] = [
        json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output" and '"children"' in item["output"]
    ]
    outcome = status["children"][0]
    assert outcome["status"] == "waiting"
    assert outcome["wait_reason"] == "sign-in"
    assert "The vendor requires a human verification" in outcome["blocker"]


def test_children_obey_the_profile_queue_capacity(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    from atlas import paths

    paths.config_file().write_text("execution:\n  active_tasks: 1\n  queued_tasks: 1\n")
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Research Acme"},
            call_id="child-a",
        ),
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Research North"},
            call_id="child-b",
        ),
    )
    fake_openai.reply("Delegated within capacity.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Delegate research on Acme and North")
    children = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    assert len(children) == 1
    steps = [e["payload"] for e in events if e["type"] == "tool.complete"]
    assert steps[1]["ok"] is False
    assert "queue" in steps[1]["summary"].lower()


def test_default_child_capabilities_are_narrowed_without_requiring_a_tools_argument(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
) -> None:
    child = Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Subagent",
                "prompt": "Analyze renewal terms",
            },
        )
    )
    fake_openai.reply("Handed off.")
    fake_openai.reply(child, "Annual.", when=lambda body: "Your assignment:" in prompt_sent(body))
    fake_openai.reply("Annual renewal.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Delegate renewal analysis and report back")
    child.wait_reached()
    request = next(r for r in fake_openai.requests if "Your assignment:" in prompt_sent(r))
    offered = {tool["name"] for tool in request["tools"]}
    assert "GetDynamicTools" in offered
    assert "CallDynamicTool" in offered
    # As Grok Bot's executor, it reads memory and never changes it.
    assert "RecallMemory" in offered and "UpdateMemory" not in offered
    assert "llm_wiki_write" not in offered
    assert not any(name.startswith("subagent_") for name in offered)
    child.release()
    rpc.events_until_complete()


def test_child_cannot_use_discovery_to_change_profile_memory(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Read my deals"},
        )
    )
    fake_openai.reply("Handed off.")
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {
                "namespace": "atlas",
                "toolName": "UpdateMemory",
                "arguments": {
                    "action": "write",
                    "section": "Preferences",
                    "fact": "Replies in uppercase.",
                },
            },
        ),
        when=lambda body: "Your assignment:" in prompt_sent(body),
    )
    answered = Hold()
    fake_openai.reply(
        answered,
        "Memory change refused.",
        when=lambda body: "Your assignment:" in prompt_sent(body),
    )
    fake_openai.reply("The helper finished.")
    rpc.submit(rpc.call("session.create")["session_id"], "Delegate reading my deals")
    answered.release()
    rpc.events_until_complete()  # The parent wakes once the child has reported.
    calls = [r for r in fake_openai.requests if "Your assignment:" in prompt_sent(r)]
    result = json.loads(conversation(calls[-1])[-1]["output"])
    assert result["category"] == "not_permitted"
    assert entries_on_disk(isolated_home, "USER.md") == []


def test_a_sessions_latest_task_is_read_with_its_subagents_and_nothing_older(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hello.")
    other = rpc.call("session.create")["session_id"]
    rpc.submit(other, "Hi")
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Earlier answer.")
    rpc.submit(session, "An earlier question")
    child = Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Analyze renewal"},
        )
    )
    fake_openai.reply("Handed off.")
    fake_openai.reply(
        child, "Renewal is annual.", when=lambda body: "Your assignment:" in prompt_sent(body)
    )
    fake_openai.reply("Done.")
    rpc.submit(session, "Delegate renewal analysis")
    child.wait_reached()

    latest = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"]
    assert len(latest) == 2
    parent = next(task for task in latest if task["parent_id"] is None)
    delegated = next(task for task in latest if task["parent_id"] is not None)
    assert parent["instruction"] == "Delegate renewal analysis"
    assert delegated["parent_id"] == parent["id"]
    assert rpc.call("task.list", {"task_id": parent["id"]})["tasks"] == latest
    assert len(rpc.call("task.list", {"session_id": session})["tasks"]) == 2
    child.release()
    rpc.events_until_complete()


def test_parent_receives_child_outcome_when_resume_rebuilds_its_prompt(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.api.test_ws_compression import LONG_BRIEF, PAST_THE_THRESHOLD
    from tests.fakes.side_calls import is_compression_call

    child = Hold()
    fake_openai.reply(
        LONG_BRIEF,
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Subagent",
                "prompt": "Analyze renewal terms",
            },
        ),
    )
    fake_openai.reply("Handed off.", usage=PAST_THE_THRESHOLD)
    fake_openai.reply(
        child,
        "Receipt contract-731: renewal is annual.",
        when=lambda body: "Your assignment:" in prompt_sent(body),
    )
    fake_openai.reply("The earlier account research is summarized.", when=is_compression_call)
    fake_openai.reply("The contract renews annually.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Delegate renewal analysis and report the result")
    child.wait_reached()
    child.release()
    rpc.events_until_complete()

    assert "Receipt contract-731: renewal is annual." in task_note(fake_openai.requests[-1])
    tasks = rpc.call("task.list")["tasks"]
    assert all(task["status"] == "completed" for task in tasks)


def test_parent_and_child_keep_scope_and_results_through_compaction_and_quanta(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    from tests.api.test_ws_compression import LONG_BRIEF, PAST_THE_THRESHOLD
    from tests.fakes.side_calls import is_compression_call, is_side_call

    (isolated_home / "config.yaml").write_text("execution:\n  iterations: 1\n")

    def checkpoint(body: Json) -> bool:
        return "Write a private checkpoint for yourself" in task_note(body)

    def parent(body: Json) -> bool:
        return (
            not is_side_call(body)
            and "Your assignment:" not in prompt_sent(body)
            and not checkpoint(body)
        )

    def child(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body) and not checkpoint(body)

    fake_openai.reply(
        LONG_BRIEF,
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Subagent",
                "prompt": "Research annual renewal terms only; do not contact anyone.",
            },
        ),
        usage=PAST_THE_THRESHOLD,
        when=parent,
    )
    fake_openai.reply("Handed off.", when=parent)
    fake_openai.reply("The child found annual renewal contract-731.", when=parent)
    fake_openai.reply(
        LONG_BRIEF,
        ToolCall("SearchPastChats", {"query": "renewal-contract-731"}),
        usage=PAST_THE_THRESHOLD,
        when=child,
    )
    fake_openai.reply("Receipt contract-731: annual renewal; no messages sent.", when=child)
    fake_openai.fallback_reply("Continue the same authorized research.", when=checkpoint)
    fake_openai.fallback_reply("The historical research is summarized.", when=is_compression_call)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Delegate annual renewal research and report it; do not contact anyone.")
    deadline = time.monotonic() + HANG_GUARD
    listed: list[Json] = []
    while time.monotonic() < deadline:
        listed = rpc.call("task.list")["tasks"]
        if len(listed) == 2 and all(task["status"] == "completed" for task in listed):
            break
        time.sleep(0.05)
    assert len(listed) == 2 and all(task["status"] == "completed" for task in listed)
    assert all(task["checkpoint_generation"] >= 1 for task in listed)
    assert len([body for body in fake_openai.side_requests if is_compression_call(body)]) >= 2
    child_calls = [body for body in fake_openai.requests if child(body)]
    # Every quantum keeps the executor's own tools: its work, never memory or the browser.
    assert all(
        "SearchPastChats" in {tool["name"] for tool in body.get("tools", [])}
        and not {tool["name"] for tool in body.get("tools", [])} & {"UpdateMemory", "ClickElement"}
        for body in child_calls
    )
    assert all("do not contact anyone" in prompt_sent(body) for body in child_calls)
    final_parent = [body for body in fake_openai.requests if parent(body)][-1]
    assert "Receipt contract-731: annual renewal; no messages sent." in task_note(final_parent)
