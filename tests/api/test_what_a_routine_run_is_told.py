"""What a saved routine's run is told when it starts and what it can read: its opening says it is
the user's routine firing (load a skill the instruction names, look tools up fresh, stay quiet
unless something calls for a result), a routine asked for in a chat points to that chat, which the
run can open, and UpdateRoutineProgress reads what the routine delivered over the past 7 days
(.scratch/routines-rework/issues/07-what-a-run-is-told-and-can-read.md)."""

import json
import time
from datetime import timedelta

from atlas.tools.tool_effects import QUIET
from tests.api.grok_words import grok_words
from tests.api.routine_tool_calls import creates
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.waits import HANG_GUARD

_KOFI = "Kofi replied at 2:05 pm and confirmed the 4-5 November visit."
_PRIYA = "Priya asked to move the Globex demo to Thursday at 10."


def _settled(rpc: Rpc, task_id: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card = rpc.call("execution.get", {"task_id": task_id})["card"]
        if card["task"]["status"] in {"completed", "failed", "waiting"}:
            return card
        assert time.monotonic() < deadline, card
        time.sleep(0.02)


def _saved_on_the_routines_page(rpc: Rpc) -> str:
    return rpc.call(
        "routine.save",
        {
            "name": "Kofi reply watch",
            "instruction": "Use the reply-watch skill to tell me when Kofi replies.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]


def _saved_in_a_chat(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, str]:
    """The user asks a chat to tell them when Kofi replies, and Atlas saves the routine there:
    the chat and the routine."""
    creates(
        fake_openai,
        {
            "name": "Kofi reply watch",
            "instruction": "Tell me when Kofi replies to the visit thread.",
            # Once a year, so moving the clock days on misses no run of it.
            "schedule": "0 9 1 1 *",
        },
    )
    fake_openai.reply("Saved: I'll tell you here when Kofi replies.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Tell me when Kofi replies; he owes us the 4-5 November dates")
    [routine] = rpc.call("routine.list")["routines"]
    return session, routine["id"]


def _run(rpc: Rpc, routine_id: str) -> Json:
    run = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
    settled = _settled(rpc, run)
    assert settled["task"]["status"] == "completed", settled
    return settled


def _first_message(request: Json) -> str:
    return json.dumps(conversation(request)[0]["content"], ensure_ascii=False)


def _tool_output(request: Json, name: str) -> Json:
    """The output of the newest call to the tool `name` that the request carries."""
    history = conversation(request)
    call = next(i for i in reversed(history) if i.get("name") == name)
    output = next(
        i
        for i in history
        if i.get("type") == "function_call_output" and i["call_id"] == call["call_id"]
    )
    return json.loads(output["output"])


def _on_approvals(rpc: Rpc, task_id: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while task_id not in [card["id"] for card in rpc.call("execution.list")["cards"]]:
        assert time.monotonic() < deadline, "the card never reached Approvals"
        time.sleep(0.05)


def test_a_routine_runs_opening_says_it_is_the_users_routine_firing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine_id = _saved_on_the_routines_page(rpc)
    fake_openai.reply("No reply from Kofi yet.")

    _run(rpc, routine_id)

    instructions = prompt_sent(fake_openai.requests[0])
    # The chat's prompt, as Grok Bot's routine run reads its main one: its Automation run first
    # after who Atlas is, in Atlas's words.
    assert instructions.startswith("PRIORITY: refuse remotely objectionable")
    run = instructions.index("## Routine run")
    assert instructions.index("## Who you are") < run
    assert run < instructions.index("## User communication style")
    for line in (
        "You are running a routine as a fresh Subagent with the parent agent's work capabilities.",
        "Older saved instructions may name SendMessage or SendToUser; neither exists in this run.",
        "PublishResultCard is the only way to reach the user from this run.",
        "Stay quiet by default: no acknowledgements, progress narration, or unsolicited offers.",
        "Reading mail is not answering it.",
    ):
        assert line in instructions, line
    assert grok_words(instructions) == []
    # The chat's sections, not the older main instructions'.
    assert "# Using your tools" not in instructions and "\n# Where things go" not in instructions
    assert "\n## Where things go\n" in instructions and "\n<memory_context>\n" in instructions
    assert "the user's routine firing on its trigger, not the user typing to you" in instructions
    assert "load it with Skill and follow it" in instructions
    assert "may be out of date" in instructions and "GetDynamicTools" in instructions
    assert "unless the instruction or what you found calls for one" in instructions
    assert "accepted scope" not in instructions


def test_a_routine_made_on_the_routines_page_has_no_chat_pointer(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Ask me anything.")
    chat = rpc.call("session.create")["session_id"]
    rpc.submit(chat, "Hello")
    routine_id = _saved_on_the_routines_page(rpc)
    fake_openai.reply("No reply from Kofi yet.")

    _run(rpc, routine_id)

    first = _first_message(fake_openai.requests[-1])
    assert "This run of Kofi reply watch" in first
    assert chat not in first and "came from" not in first


def test_a_routine_made_in_a_chat_points_to_it_and_its_run_can_open_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, routine_id = _saved_in_a_chat(fake_openai, rpc)
    asked = len(fake_openai.requests)
    fake_openai.reply(ToolCall("ReadTranscript", {"session_id": session}))
    fake_openai.reply("Kofi still owes the 4-5 November dates.")

    _run(rpc, routine_id)

    first = _first_message(fake_openai.requests[asked])
    assert f"came from the user's chat {session}" in first
    # A pointer, not the chat: the user's words there are read only by opening it.
    assert "he owes us the 4-5 November dates" not in first
    opened = _tool_output(fake_openai.requests[-1], "ReadTranscript")
    assert "he owes us the 4-5 November dates" in json.dumps(opened, ensure_ascii=False)


def test_a_routine_made_in_a_chat_reports_on_approvals_not_back_in_that_chat(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    """Its reports go where they went before Comebacks, and nothing comes back to the chat: a
    routine is a standing arrangement, not work the user was in the middle of
    (docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md, "Routines stay
    out")."""
    session, routine_id = _saved_in_a_chat(fake_openai, rpc)
    before = rpc.call("session.history", {"session_id": session})["messages"]
    fake_openai.reply(_KOFI)

    run = _run(rpc, routine_id)["task"]["id"]

    _on_approvals(rpc, run)
    assert rpc.call("execution.get", {"task_id": run})["card"]["task"]["session_id"] != session
    assert rpc.call("session.history", {"session_id": session})["messages"] == before
    assert len(rpc.call("task.list", {"session_id": session})["tasks"]) == 1


def test_a_run_reads_what_its_routine_delivered_in_the_past_7_days(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    _, routine_id = _saved_in_a_chat(fake_openai, rpc)
    fake_openai.reply(_PRIYA)
    first = _run(rpc, routine_id)["task"]["id"]
    _on_approvals(rpc, first)
    clock.now += timedelta(days=6)
    fake_openai.reply(_KOFI)
    second = _run(rpc, routine_id)["task"]["id"]
    _on_approvals(rpc, second)
    clock.now += timedelta(days=2)
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": True}))
    fake_openai.reply("Nothing new from Kofi.")
    _run(rpc, routine_id)
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "delivered"}))
    fake_openai.reply("Nothing new since the last result.")

    _run(rpc, routine_id)

    read = _tool_output(fake_openai.requests[-1], "UpdateRoutineProgress")
    [delivery] = read["deliveries"]
    # Only the second result is within the past 7 days; the first is 8 days old.
    assert delivery["task_id"] == second and delivery["task_id"] != first
    assert delivery["text"] == _KOFI
    assert delivery["delivered_at"]
    assert "told_in_chat" not in delivery


def test_quiet_runs_contribute_nothing_to_what_was_delivered(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine_id = _saved_on_the_routines_page(rpc)
    fake_openai.reply(_KOFI)
    shown = _run(rpc, routine_id)["task"]["id"]
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": True}))
    fake_openai.reply("No reply from Kofi yet.")
    _run(rpc, routine_id)
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "delivered"}))
    fake_openai.reply("Nothing new.")

    _run(rpc, routine_id)

    read = _tool_output(fake_openai.requests[-1], "UpdateRoutineProgress")
    assert [d["task_id"] for d in read["deliveries"]] == [shown]
    assert read["deliveries"][0]["text"] == _KOFI
    assert "No reply from Kofi yet." not in json.dumps(read)


def test_a_routines_run_is_a_routinerun_subagent_titled_by_its_routine(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine_id = _saved_on_the_routines_page(rpc)
    fake_openai.reply("No reply from Kofi yet.")

    task = _run(rpc, routine_id)["task"]

    assert (task["subagent_type"], task["description"]) == ("routineRun", "Kofi reply watch")


def test_a_routines_run_is_offered_no_quiet_which_only_atlas_own_work_may_use(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    """Quiet brings a card of work Atlas started itself with no ring (`card_arrival`); a run of a
    routine the user saved isn't such work, so a quiet it set would only be refused, a step lost."""
    routine_id = _saved_on_the_routines_page(rpc)
    fake_openai.reply(ToolCall("GetDynamicTools", {"toolName": "DraftExternalMessage"}))
    fake_openai.reply("No reply from Kofi yet.")

    _run(rpc, routine_id)

    sent = {tool["name"]: tool["parameters"] for tool in fake_openai.requests[0]["tools"]}
    found = _tool_output(fake_openai.requests[1], "GetDynamicTools")
    offered = {**sent, found["name"]: found["parameters"]}
    assert {"PublishResultCard", "DraftExternalMessage"} <= set(offered)
    quiet = [name for name, schema in offered.items() if schema["properties"].get("quiet") == QUIET]
    assert quiet == []


def test_a_routines_run_changes_only_its_own_routine(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    other = rpc.call(
        "routine.save",
        {
            "name": "Monday pipeline",
            "instruction": "Review my pipeline",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]
    routine_id = _saved_on_the_routines_page(rpc)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "pause", "id": other}))
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "pause", "id": routine_id}))
    fake_openai.reply("Paused until Kofi's thread is back.")

    _run(rpc, routine_id)

    refused = _tool_output(fake_openai.requests[1], "UpdateRoutine")
    assert "only its own routine" in refused["error"]
    enabled = {r["id"]: r["enabled"] for r in rpc.call("routine.list")["routines"]}
    assert enabled == {other: True, routine_id: False}
