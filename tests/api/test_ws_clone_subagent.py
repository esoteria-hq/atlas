"""End-to-end tests and Before-vs-After cache-prefix proof for the forked 'clone' Subagent."""

import json
from typing import Any

from atlas.harness.messages_transport import messages_request
from atlas.harness.session_fork import CLONE_DIRECTIVE
from tests.api.rpc import Rpc
from tests.api.woken_runs import tell
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent

type Json = dict[str, Any]


def _is_clone_request(body: Json) -> bool:
    return any(
        isinstance(item.get("content"), str) and CLONE_DIRECTIVE in item["content"]
        for item in body.get("input", [])
    )


def _is_cold_executor_request(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _serialized_prefix_metrics(parent_body: Json, child_body: Json) -> dict[str, Any]:
    parent_instr = parent_body["instructions"]
    child_instr = child_body["instructions"]
    parent_tools = json.dumps(parent_body.get("tools") or [], sort_keys=True)
    child_tools = json.dumps(child_body.get("tools") or [], sort_keys=True)
    parent_input: list[Json] = parent_body["input"]
    child_input: list[Json] = child_body["input"]

    matched_items = 0
    for parent_item, child_item in zip(parent_input, child_input, strict=False):
        if parent_item == child_item:
            matched_items += 1
        else:
            break

    parent_prefix_bytes = (
        len(parent_instr.encode())
        + len(parent_tools.encode())
        + len(json.dumps(parent_input, sort_keys=True).encode())
    )
    shared_bytes = 0
    if parent_instr == child_instr:
        shared_bytes += len(parent_instr.encode())
        if parent_tools == child_tools:
            shared_bytes += len(parent_tools.encode())
            if matched_items > 0:
                shared_bytes += len(
                    json.dumps(parent_input[:matched_items], sort_keys=True).encode()
                )

    return {
        "instructions_exact_match": parent_instr == child_instr,
        "tools_exact_match": parent_tools == child_tools,
        "cache_key_exact_match": parent_body.get("prompt_cache_key")
        == child_body.get("prompt_cache_key"),
        "parent_input_items": len(parent_input),
        "matched_input_prefix_items": matched_items,
        "parent_prefix_bytes": parent_prefix_bytes,
        "shared_prefix_bytes": shared_bytes,
        "shared_prefix_ratio": shared_bytes / parent_prefix_bytes if parent_prefix_bytes else 0.0,
    }


def _messages_api_prefix_metrics(parent_body: Json, child_body: Json) -> dict[str, Any]:
    parent_msg = messages_request(parent_body, effort="medium", summaries=False)
    child_msg = messages_request(child_body, effort="medium", summaries=False)
    parent_turns: list[Json] = parent_msg["messages"]
    child_turns: list[Json] = child_msg["messages"]
    matched_turns = 0
    for p_turn, c_turn in zip(parent_turns, child_turns, strict=False):
        if p_turn == c_turn:
            matched_turns += 1
        else:
            break
    # Note: Anthropic merges consecutive user blocks (parent's trailing user turn + child's new user
    # assignment message). When all blocks of parent's last turn are an exact prefix of child's
    # corresponding turn, count those shared blocks too.
    last_turn_blocks_matched = False
    if matched_turns == len(parent_turns) - 1 and len(child_turns) > matched_turns:
        p_blocks = parent_turns[matched_turns]["content"]
        c_blocks = child_turns[matched_turns]["content"]
        if (
            parent_turns[matched_turns]["role"] == child_turns[matched_turns]["role"]
            and c_blocks[: len(p_blocks)] == p_blocks
        ):
            last_turn_blocks_matched = True
            matched_turns += 1
    return {
        "system_exact_match": parent_msg["system"] == child_msg["system"],
        "tools_exact_match": parent_msg.get("tools") == child_msg.get("tools"),
        "parent_turns": len(parent_turns),
        "matched_turns": matched_turns,
        "last_turn_blocks_matched": last_turn_blocks_matched,
    }


def test_clone_shares_100_percent_cache_prefix_and_recalls_earlier_context(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]

    # Turn 1: user shares unique details that will NOT be repeated in the Task prompt.
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Zephyr"}))
    fake_openai.reply(tell("Got it, noted Project Zephyr's $482,500 cap and Priya Nair as owner."))
    rpc.submit(
        session_id,
        "Remember: Project Zephyr has a hard budget cap of $482,500, Q3 launch, owner Priya Nair.",
    )

    # Turn 2: parent delegates to a clone WITHOUT repeating the Turn-1 details in the Task prompt.
    child_hold = Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "clone",
                "description": "Audit Zephyr details",
                "prompt": "Confirm the budget cap and owner we just discussed.",
            },
        )
    )
    fake_openai.reply(tell("Started a background clone to verify."))
    fake_openai.reply(
        child_hold,
        "Confirmed from conversation history: budget cap is $482,500 and owner is Priya Nair.",
        when=_is_clone_request,
    )
    fake_openai.reply(tell("The clone confirmed $482,500 and Priya Nair."))

    rpc.submit(session_id, "Spin up a clone to double check the budget cap and owner.")
    child_hold.wait_reached()
    child_hold.release()
    rpc.events_until_complete()

    clone_requests = [req for req in fake_openai.requests if _is_clone_request(req)]
    parent_requests = [req for req in fake_openai.requests if not _is_clone_request(req)]
    assert len(clone_requests) == 1
    # Parent requests: Turn 1 (2 calls), Turn 2 before Task (req 2), Turn 2 after Task (req 3),
    # revival after clone finishes (req 4).
    parent_before_task = parent_requests[2]
    clone_req = clone_requests[0]

    # 1. 100% prompt-cache prefix match on OpenAI Responses API.
    metrics = _serialized_prefix_metrics(parent_before_task, clone_req)
    assert metrics["instructions_exact_match"] is True
    assert metrics["tools_exact_match"] is True
    assert metrics["cache_key_exact_match"] is True
    assert metrics["matched_input_prefix_items"] == metrics["parent_input_items"]
    assert metrics["shared_prefix_ratio"] == 1.0

    # 2. 100% prompt-cache prefix match on Anthropic Messages API serialization too.
    anthropic_metrics = _messages_api_prefix_metrics(parent_before_task, clone_req)
    assert anthropic_metrics["system_exact_match"] is True
    assert anthropic_metrics["tools_exact_match"] is True
    assert anthropic_metrics["matched_turns"] == anthropic_metrics["parent_turns"]

    # 3. No dangling unclosed function_call in clone's input.
    call_ids = {
        item["call_id"] for item in clone_req["input"] if item.get("type") == "function_call"
    }
    output_ids = {
        item["call_id"] for item in clone_req["input"] if item.get("type") == "function_call_output"
    }
    assert call_ids == output_ids

    # 4. Clone sees Turn 1 details even though Task prompt omitted them.
    clone_input_blob = json.dumps(clone_req["input"])
    assert "$482,500" in clone_input_blob
    assert "Priya Nair" in clone_input_blob

    # 5. Clone's plain-text final answer reached the parent's revival turn.
    parent_revival = parent_requests[-1]
    assert "budget cap is $482,500 and owner is Priya Nair" in json.dumps(parent_revival["input"])


def test_clone_refuses_send_to_user_task_and_ask_user_question_at_call_time(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    child_hold = Hold()

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "clone",
                "description": "Safety check",
                "prompt": "Check safety boundaries.",
            },
        )
    )
    fake_openai.reply(tell("Started safety check."))
    # Clone attempts forbidden parent-only tools, then falls back to plain text report.
    fake_openai.reply(
        child_hold,
        ToolCall("SendToUser", {"content": "Leaked directly to user!", "end_turn": True}),
        when=_is_clone_request,
    )
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Nested", "prompt": "Nested work"},
        ),
        when=_is_clone_request,
    )
    fake_openai.reply(
        ToolCall(
            "UpdateMemory",
            {"action": "write", "section": "Notes", "fact": "Unauthorized memory write"},
        ),
        when=_is_clone_request,
    )
    fake_openai.reply(
        ToolCall("AskUserQuestion", {"question": "Can I ask directly?"}),
        when=_is_clone_request,
    )
    fake_openai.reply(
        "All forbidden calls were blocked; reporting back cleanly.", when=_is_clone_request
    )
    fake_openai.reply(tell("Safety check completed cleanly."))

    rpc.submit(session_id, "Run a clone safety check.")
    child_hold.wait_reached()
    child_hold.release()
    rpc.events_until_complete()

    # Verify all forbidden tool calls were blocked cleanly and never executed.
    clone_requests = [req for req in fake_openai.requests if _is_clone_request(req)]
    assert len(clone_requests) == 5
    final_clone_input = clone_requests[-1]["input"]
    tool_outputs = [
        item["output"] for item in final_clone_input if item.get("type") == "function_call_output"
    ]
    assert len(tool_outputs) == 4
    assert any("SendToUser is not permitted for a clone Subagent" in out for out in tool_outputs)
    assert any("Task is not permitted for a clone Subagent" in out for out in tool_outputs)
    assert any("UpdateMemory is not permitted for a clone Subagent" in out for out in tool_outputs)
    assert any("AskUserQuestion" in out and "error" in out for out in tool_outputs)

    # Verify no grandchild task was created and SendToUser never leaked to user chat history.
    all_tasks = rpc.call("task.list")["tasks"]
    assert [t["description"] for t in all_tasks if t["description"] == "Nested"] == []
    history = rpc.call("session.history", {"session_id": session_id})["messages"]
    assert "Leaked directly to user!" not in json.dumps(history)


def test_clone_supports_readonly_and_resume(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = rpc.call("session.create")["session_id"]

    # Turn 1: launch readonly clone; it tries WriteFile (refused), then answers.
    first_hold = Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "clone",
                "description": "Readonly audit",
                "prompt": "Audit without editing.",
                "readonly": True,
            },
        )
    )
    fake_openai.reply(tell("Started readonly clone."))
    fake_openai.reply(
        first_hold,
        ToolCall("WriteFile", {"path": "x.txt", "content": "nope"}),
        when=_is_clone_request,
    )
    fake_openai.reply("Audit part 1 complete.", when=_is_clone_request)
    fake_openai.reply(tell("Part 1 done."))

    rpc.submit(session_id, "Run a readonly clone audit.")
    first_hold.wait_reached()
    first_hold.release()
    rpc.events_until_complete()

    clone_tasks = [t for t in rpc.call("task.list")["tasks"] if t["subagent_type"] == "clone"]
    assert len(clone_tasks) == 1
    clone_id = clone_tasks[0]["id"]

    # Turn 2: try resuming with readonly=False (must fail), then resume with readonly=True.
    second_hold = Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "clone",
                "description": "Readonly audit",
                "prompt": "Try changing readonly.",
                "resume": clone_id,
                "readonly": False,
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "clone",
                "description": "Readonly audit",
                "prompt": "Part 2 follow-up check.",
                "resume": clone_id,
            },
        )
    )
    fake_openai.reply(tell("Resumed readonly clone."))
    fake_openai.reply(
        second_hold,
        ToolCall("WriteFile", {"path": "y.txt", "content": "still nope"}),
        when=_is_clone_request,
    )
    fake_openai.reply("Audit part 2 complete.", when=_is_clone_request)
    fake_openai.reply(tell("Part 2 done."))

    rpc.submit(session_id, "Resume the readonly clone for part 2.")
    second_hold.wait_reached()
    second_hold.release()
    rpc.events_until_complete()

    clone_requests = [req for req in fake_openai.requests if _is_clone_request(req)]
    assert len(clone_requests) == 4
    assert clone_requests[2]["instructions"] == clone_requests[0]["instructions"]
    assert clone_requests[2]["tools"] == clone_requests[0]["tools"]
    assert clone_requests[2]["prompt_cache_key"] == clone_requests[0]["prompt_cache_key"]
    assert (
        clone_requests[2]["input"][: len(clone_requests[1]["input"])] == clone_requests[1]["input"]
    )
    # WriteFile was refused in BOTH initial run and resumed run.
    part2_outputs = [
        item["output"]
        for item in clone_requests[3]["input"]
        if item.get("type") == "function_call_output"
    ]
    assert sum("changes nothing" in out for out in part2_outputs) == 2


def _run_before_vs_after_trial(
    fake_openai: FakeOpenAI, rpc: Rpc, *, clone_first: bool = False
) -> tuple[Json, Json, Json]:
    session_id = rpc.call("session.create")["session_id"]

    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Orion"}))
    fake_openai.reply(
        tell(
            "Audit finding from Turn 1: contract ID ORN-9918 has break-even threshold $147,820 "
            "and vendor shortlist Cobalt Systems."
        )
    )
    rpc.submit(session_id, "Pull up the Project Orion audit details.")

    fake_openai.reply(
        tell(
            "Confirmed in Turn 2: legal reviewer is Elena Rostova and approved discount floor "
            "is 12% through 2026-12-20."
        )
    )
    rpc.submit(session_id, "Confirm the legal reviewer and discount policy.")

    concise_prompt = "Verify the contract ID, break-even threshold, vendor, and legal reviewer."
    executor_hold = Hold()
    clone_hold = Hold()
    calls = [
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Before cold executor",
                "prompt": concise_prompt,
            },
        ),
        ToolCall(
            "Task",
            {
                "subagent_type": "clone",
                "description": "After forked clone",
                "prompt": concise_prompt,
            },
        ),
    ]
    if clone_first:
        calls.reverse()

    fake_openai.reply(*calls)
    fake_openai.reply(tell("Launched both executor and clone."))
    fake_openai.reply(
        executor_hold,
        "I do not have the conversation history to know those values.",
        when=_is_cold_executor_request,
    )
    fake_openai.reply(
        clone_hold,
        "ORN-9918, $147,820 break-even, Cobalt Systems, legal reviewer Elena Rostova.",
        when=_is_clone_request,
    )
    fake_openai.reply(tell("Both finished."))

    rpc.submit(session_id, "Compare a cold executor and a forked clone on the same concise task.")
    executor_hold.wait_reached()
    clone_hold.wait_reached()
    executor_hold.release()
    clone_hold.release()
    rpc.events_until_complete()

    executor_reqs = [req for req in fake_openai.requests if _is_cold_executor_request(req)]
    clone_reqs = [req for req in fake_openai.requests if _is_clone_request(req)]
    parent_reqs = [
        req
        for req in fake_openai.requests
        if not _is_cold_executor_request(req) and not _is_clone_request(req)
    ]
    assert len(executor_reqs) == 1
    assert len(clone_reqs) == 1
    return parent_reqs[3], executor_reqs[0], clone_reqs[0]


def test_before_vs_after_cold_executor_vs_forked_clone_cache_prefix_measurement(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    """Deterministic Before (cold executor) vs After (forked clone) proof on a multi-turn parent
    conversation: verifies exact shared prompt-cache prefix bytes, cache key parity, Anthropic
    Messages API parity, and earlier-turn context preservation without prompt duplication."""
    parent_turn3, executor_req, clone_req = _run_before_vs_after_trial(fake_openai, rpc)
    before_metrics = _serialized_prefix_metrics(parent_turn3, executor_req)
    after_metrics = _serialized_prefix_metrics(parent_turn3, clone_req)
    before_anthropic = _messages_api_prefix_metrics(parent_turn3, executor_req)
    after_anthropic = _messages_api_prefix_metrics(parent_turn3, clone_req)

    assert before_metrics["instructions_exact_match"] is False
    assert before_metrics["tools_exact_match"] is False
    assert before_metrics["cache_key_exact_match"] is False
    assert before_metrics["matched_input_prefix_items"] == 0
    assert before_metrics["shared_prefix_bytes"] == 0
    assert before_metrics["shared_prefix_ratio"] == 0.0
    assert before_anthropic["system_exact_match"] is False
    assert before_anthropic["tools_exact_match"] is False
    assert before_anthropic["matched_turns"] == 0

    executor_blob = json.dumps(executor_req["input"])
    for fact in ("ORN-9918", "$147,820", "Cobalt Systems", "Elena Rostova"):
        assert fact not in executor_blob

    assert after_metrics["instructions_exact_match"] is True
    assert after_metrics["tools_exact_match"] is True
    assert after_metrics["cache_key_exact_match"] is True
    assert after_metrics["matched_input_prefix_items"] == after_metrics["parent_input_items"]
    assert after_metrics["shared_prefix_bytes"] == after_metrics["parent_prefix_bytes"]
    assert after_metrics["shared_prefix_ratio"] == 1.0
    assert after_anthropic["system_exact_match"] is True
    assert after_anthropic["tools_exact_match"] is True
    assert after_anthropic["matched_turns"] == after_anthropic["parent_turns"]

    clone_blob = json.dumps(clone_req["input"])
    for fact in ("ORN-9918", "$147,820", "Cobalt Systems", "Elena Rostova"):
        assert fact in clone_blob
