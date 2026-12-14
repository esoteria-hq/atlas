"""Following up on a Subagent through Task: resuming a finished one with its context,
waiting for a short one inside the run, and checking one's recent steps."""

import json
import time
from pathlib import Path

import pytest

from atlas import config
from atlas.harness import control, delegation
from atlas.store import tasks
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD, until


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def _start(prompt: str, call_id: str, **more: object) -> ToolCall:
    return ToolCall(
        "Task",
        {"subagent_type": "executor", "description": "Renewals", "prompt": prompt, **more},
        call_id=call_id,
    )


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    *_, item = (
        item
        for body in fake_openai.requests
        for item in conversation(body)
        if item.get("call_id") == call_id and item["type"] == "function_call_output"
    )
    return json.loads(item["output"])


def _settled(rpc: Rpc) -> list[Json]:
    deadline = time.monotonic() + HANG_GUARD
    listed = rpc.call("task.list")["tasks"]
    while not all(task["status"] == "completed" for task in listed):
        assert time.monotonic() < deadline, [(t["status"], t["wait_reason"]) for t in listed]
        time.sleep(0.05)
        listed = rpc.call("task.list")["tasks"]
    return listed


def test_a_finished_subagent_is_resumed_with_its_context(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(_start("Find Acme's renewal date.", "first"), when=_parent)
    answered = Hold()
    fake_openai.reply(answered, "Renewal: 1 March.", when=_child)
    fake_openai.fallback_reply("Done.", when=_parent)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "When does Acme renew?")
    answered.release()
    rpc.events_until_complete(session_id=session)
    [first] = [task for task in _settled(rpc) if task["parent_id"]]

    fake_openai.reply(
        _start("Now find Globex's renewal date.", "again", resume=first["id"]), when=_parent
    )
    fake_openai.reply("Globex: 1 June.", when=_child)
    rpc.submit(session, "And Globex?")
    children = [task for task in _settled(rpc) if task["parent_id"]]

    assert len(children) == 2
    assert {child["session_id"] for child in children} == {first["session_id"]}
    resumed = [body for body in fake_openai.requests if _child(body)][-1]
    said = json.dumps(conversation(resumed))
    assert "Renewal: 1 March." in said and "Now find Globex's renewal date." in said
    assert _output(fake_openai, "again")["status"] in {"ready", "running", "completed"}


def test_a_running_subagent_cannot_be_resumed(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    child = Hold()
    fake_openai.reply(_start("Find Acme's renewal date.", "first"), when=_parent)
    fake_openai.reply(child, "Renewal: 1 March.", when=_child)
    fake_openai.reply("On it.", when=_parent)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "When does Acme renew?")
    child.wait_reached()
    [running] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    fake_openai.reply(_start("Also Globex.", "again", resume=running["id"]), when=_parent)
    fake_openai.fallback_reply("Still on it.", when=_parent)

    rpc.submit(session, "And Globex?")

    assert "still running" in _output(fake_openai, "again")["error"]
    child.release()
    _settled(rpc)


def test_a_subagent_waited_for_reports_inside_the_same_run(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        _start("Find Acme's renewal date.", "wait", run_in_background=False), when=_parent
    )
    fake_openai.reply("Renewal: 1 March.", when=_child)
    fake_openai.fallback_reply("Acme renews on 1 March.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "When does Acme renew?")

    waited = _output(fake_openai, "wait")
    assert (waited["status"], waited["result"]) == ("completed", "Renewal: 1 March.")
    _settled(rpc)
    parent_runs = [body for body in fake_openai.requests if _parent(body)]
    assert len(parent_runs) == 2


def test_a_subagent_that_runs_past_the_wait_reports_as_a_message(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    (isolated_home / "config.yaml").write_text("execution:\n  subagent_wait_seconds: 0.5\n")
    child = Hold()
    fake_openai.reply(
        _start("Find Acme's renewal date.", "wait", run_in_background=False), when=_parent
    )
    fake_openai.reply(child, "Renewal: 1 March.", when=_child)
    fake_openai.fallback_reply("Acme renews on 1 March.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "When does Acme renew?")

    assert "Still running past the wait" in _output(fake_openai, "wait")["note"]
    child.release()
    _settled(rpc)


def test_checking_a_subagent_shows_its_recent_steps(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    child = Hold()
    fake_openai.reply(_start("Find Acme's renewal date.", "first"), when=_parent)
    fake_openai.reply("On it.", when=_parent)
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme renewal"}), when=_child)
    fake_openai.reply(child, "Renewal: 1 March.", when=_child)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "When does Acme renew?")
    child.wait_reached()
    fake_openai.reply(ToolCall("CheckSubagent", call_id="check"), when=_parent)
    fake_openai.fallback_reply("Still finding it.", when=_parent)

    rpc.submit(session, "How's it going?")

    [checked] = _output(fake_openai, "check")["children"]
    assert [step["name"] for step in checked["recent_steps"]] == ["SearchPastChats"]
    assert checked["description"] == "Renewals"
    child.release()
    _settled(rpc)


def test_a_running_subagent_is_steered_without_starting_again(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(delegation, "READ_WITHIN_SECONDS", 0)
    cut = Hold()
    fake_openai.reply(_start("Compare Acme's renewals.", "first"), when=_parent)
    fake_openai.reply("On it.", when=_parent)
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme renewals"}), when=_child)
    fake_openai.reply("Comparing both ", cut, "never sent", when=_child)
    fake_openai.reply("The current contract renews annually.", when=_child)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Compare Acme's renewals")
    cut.wait_reached()
    [child] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    steer = {"subagent_id": child["id"], "message": "Only the current contract."}
    fake_openai.reply(ToolCall("MessageSubagent", steer, call_id="steer"), when=_parent)
    fake_openai.fallback_reply("Told it to use the current contract.", when=_parent)

    rpc.submit(session, "Only the current contract")
    cut.release()
    listed = _settled(rpc)

    assert "error" not in _output(fake_openai, "steer")
    [steered] = [task for task in listed if task["parent_id"]]
    assert (steered["id"], steered["result"]) == (
        child["id"],
        "The current contract renews annually.",
    )
    last = json.dumps(conversation([body for body in fake_openai.requests if _child(body)][-1]))
    assert "From Atlas: Only the current contract." in last
    assert "SearchPastChats" in last


def test_a_helper_busy_on_a_long_step_reads_the_words_at_its_next_without_holding_the_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(control, "STUCK_SECONDS", 600.0)
    monkeypatch.setattr(delegation, "READ_WITHIN_SECONDS", 0.2)
    long_step = Hold()
    fake_openai.reply(_start("Compare Acme's renewals.", "first"), when=_parent)
    fake_openai.reply("On it.", when=_parent)
    fake_openai.reply("Comparing both ", long_step, "never sent", when=_child)
    fake_openai.reply("The current contract renews annually.", when=_child)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Compare Acme's renewals")
    long_step.wait_reached()
    [child] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    steer = {"subagent_id": child["id"], "message": "Only the current contract."}
    fake_openai.reply(ToolCall("MessageSubagent", steer, call_id="steer"), when=_parent)
    fake_openai.fallback_reply("Told it to use the current contract.", when=_parent)

    rpc.call("prompt.submit", {"session_id": session, "text": "Only the current contract"})
    until(
        lambda: any(
            item.get("call_id") == "steer" and item["type"] == "function_call_output"
            for body in fake_openai.requests
            for item in conversation(body)
        )
    )
    rpc.events_until_complete(session_id=session)
    long_step.release()
    listed = _settled(rpc)

    assert "error" not in _output(fake_openai, "steer")
    [steered] = [task for task in listed if task["parent_id"]]
    assert steered["result"] == "The current contract renews annually."
    last = json.dumps(conversation([body for body in fake_openai.requests if _child(body)][-1]))
    assert "From Atlas: Only the current contract." in last


def test_a_finished_subagent_is_not_steered_but_resumed(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(_start("Find Acme's renewal date.", "first"), when=_parent)
    answered = Hold()
    fake_openai.reply(answered, "Renewal: 1 March.", when=_child)
    fake_openai.fallback_reply("Done.", when=_parent)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "When does Acme renew?")
    answered.release()
    rpc.events_until_complete(session_id=session)
    [child] = [task for task in _settled(rpc) if task["parent_id"]]
    steer = {"subagent_id": child["id"], "message": "Also Globex."}
    fake_openai.reply(ToolCall("MessageSubagent", steer, call_id="steer"), when=_parent)

    rpc.submit(session, "And Globex?")
    _settled(rpc)

    assert "resume" in _output(fake_openai, "steer")["error"]


def test_stopping_all_stops_every_running_subagent_and_says_what_had_finished(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    globex = Hold()
    fake_openai.reply(
        _start("Research Acme.", "acme"), _start("Research Globex.", "globex"), when=_parent
    )
    fake_openai.reply("Two are researching.", when=_parent)
    fake_openai.reply(
        "Acme sells widgets.", when=lambda body: _child(body) and "Acme" in prompt_sent(body)
    )
    fake_openai.reply(
        globex,
        "Globex sells gadgets.",
        when=lambda body: _child(body) and "Globex" in prompt_sent(body),
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme and Globex")
    globex.wait_reached()
    deadline = time.monotonic() + HANG_GUARD
    while not any(
        t["status"] == "completed" for t in rpc.call("task.list")["tasks"] if t["parent_id"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    fake_openai.reply(ToolCall("StopSubagent", {"all": True}, call_id="stop"), when=_parent)
    fake_openai.fallback_reply("Stopped.", when=_parent)

    rpc.submit(session, "Stop everything")

    children = {t["instruction"]: t for t in rpc.call("task.list")["tasks"] if t["parent_id"]}
    outcome = _output(fake_openai, "stop")
    assert outcome["already_finished"] == [children["Research Acme."]["id"]]
    assert outcome["stopped"] == [children["Research Globex."]["id"]]
    assert outcome["not_stopped"] == []
    globex.release()


def test_a_step_a_stop_cut_off_reads_as_stopped_when_checked(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    child = Hold()
    fake_openai.reply(_start("Find Acme's renewal date.", "first"), when=_parent)
    fake_openai.reply("On it.", when=_parent)
    fake_openai.reply(child, "Renewal: 1 March.", when=_child)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "When does Acme renew?")
    child.wait_reached()
    [running] = [t for t in rpc.call("task.list")["tasks"] if t["parent_id"]]
    database = connect()
    found = tasks.find(database, running["id"])
    assert found
    tasks.start_step(database, found, "cut", "SearchPastChats", "{}")
    fake_openai.reply(ToolCall("StopSubagent", {"all": True}, call_id="stop"), when=_parent)
    fake_openai.reply(ToolCall("CheckSubagent", call_id="check"), when=_parent)
    fake_openai.fallback_reply("Stopped.", when=_parent)

    rpc.submit(session, "Stop it")

    [checked] = _output(fake_openai, "check")["children"]
    assert checked["status"] == "stopped"
    assert checked["recent_steps"] == [
        {"name": "SearchPastChats", "summary": "", "status": "stopped"}
    ]
    child.release()


def test_a_queued_subagent_is_steered_when_it_starts(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    (isolated_home / "config.yaml").write_text("execution:\n  active_children: 1\n")
    acme = Hold()
    fake_openai.reply(
        _start("Research Acme.", "acme"), _start("Research Globex.", "globex"), when=_parent
    )
    fake_openai.reply("Two are researching.", when=_parent)
    fake_openai.reply(
        acme,
        "Acme sells widgets.",
        when=lambda body: _child(body) and "Research Acme." in prompt_sent(body),
    )
    fake_openai.reply(
        "Globex sells gadgets.",
        when=lambda body: _child(body) and "Research Globex." in prompt_sent(body),
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme and Globex")
    acme.wait_reached()
    [queued] = [t for t in rpc.call("task.list")["tasks"] if t["instruction"] == "Research Globex."]
    assert queued["status"] == "ready"
    steer = {"subagent_id": queued["id"], "message": "Only Globex's pricing."}
    fake_openai.reply(ToolCall("MessageSubagent", steer, call_id="steer"), when=_parent)
    fake_openai.fallback_reply("Told it.", when=_parent)

    rpc.submit(session, "Only Globex's pricing")
    acme.release()
    _settled(rpc)

    assert "error" not in _output(fake_openai, "steer")
    [globex] = [
        body
        for body in fake_openai.requests
        if _child(body) and "Research Globex." in prompt_sent(body)
    ]
    assert "From Atlas: Only Globex's pricing." in json.dumps(conversation(globex))
    assert json.dumps(globex).count("Only Globex's pricing.") == 1


def test_an_earlier_turns_subagent_is_checked_by_its_id(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(_start("Find Acme's renewal date.", "first"), when=_parent)
    answered = Hold()
    fake_openai.reply(answered, "Renewal: 1 March.", when=_child)
    fake_openai.fallback_reply("Done.", when=_parent)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "When does Acme renew?")
    answered.release()
    rpc.events_until_complete(session_id=session)
    [first] = [task for task in _settled(rpc) if task["parent_id"]]
    check = {"subagent_id": first["id"]}
    fake_openai.reply(ToolCall("CheckSubagent", check, call_id="check"), when=_parent)

    rpc.submit(session, "What did it find?")
    _settled(rpc)

    [checked] = _output(fake_openai, "check")["children"]
    assert (checked["subagent_id"], checked["result"]) == (first["id"], "Renewal: 1 March.")


def test_a_resumed_subagent_keeps_its_readonly_setting(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(_start("Find Acme's renewal date.", "first"), when=_parent)
    answered = Hold()
    fake_openai.reply(answered, "Renewal: 1 March.", when=_child)
    fake_openai.fallback_reply("Done.", when=_parent)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "When does Acme renew?")
    answered.release()
    rpc.events_until_complete(session_id=session)
    [first] = [task for task in _settled(rpc) if task["parent_id"]]
    database = connect()
    database.execute("UPDATE tasks SET readonly = 1 WHERE id = ?", (first["id"],))
    database.commit()
    database.close()
    again = _start("Now Globex.", "again", resume=first["id"])
    fake_openai.reply(again, when=_parent)
    fake_openai.reply(
        ToolCall("WriteFile", {"path": "x.txt", "content": "nope"}, call_id="write"),
        when=_child,
    )
    fake_openai.reply("Globex: 1 June.", when=_child)

    rpc.submit(session, "And Globex?")
    listed = _settled(rpc)

    assert _output(fake_openai, "again")["readonly"] is True
    assert "does not exist" in _output(fake_openai, "write")["error"]
    resumed_child = [body for body in fake_openai.requests if _child(body)][-1]
    assert "WriteFile" not in {tool["name"] for tool in resumed_child["tools"]}
    assert len([task for task in listed if task["parent_id"]]) == 2


def _calls(body: Json) -> dict[str, Json]:
    return {item["call_id"]: item for item in conversation(body) if item["type"] == "function_call"}


def test_a_chat_stored_with_the_old_subagent_tools_steers_resumes_and_replays_as_named_now(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(delegation, "READ_WITHIN_SECONDS", 0)
    cut = Hold()
    started = {"subagent_type": "executor", "description": "Renewals"}
    first = {**started, "prompt": "Compare Acme's renewals."}
    fake_openai.reply(ToolCall("subagent_start", first, call_id="first"), when=_parent)
    fake_openai.reply("On it.", when=_parent)
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme renewals"}), when=_child)
    fake_openai.reply("Comparing both ", cut, "never sent", when=_child)
    fake_openai.reply("The current contract renews annually.", when=_child)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Compare Acme's renewals")
    cut.wait_reached()
    [child] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    steer = {"task_id": child["id"], "text": "Only the current contract."}
    fake_openai.reply(ToolCall("subagent_message", steer, call_id="steer"), when=_parent)
    fake_openai.fallback_reply("Told it to use the current contract.", when=_parent)
    rpc.submit(session, "Only the current contract")
    cut.release()
    _settled(rpc)
    resume = {**started, "prompt": "Now Globex's.", "resume": child["id"]}
    fake_openai.reply(ToolCall("subagent_start", resume, call_id="again"), when=_parent)
    fake_openai.reply("Globex renews monthly.", when=_child)

    rpc.submit(session, "And Globex's?")
    children = [task for task in _settled(rpc) if task["parent_id"]]

    assert "error" not in _output(fake_openai, "steer")
    assert "error" not in _output(fake_openai, "again")
    assert {each["session_id"] for each in children} == {child["session_id"]}
    resumed = json.dumps(conversation([body for body in fake_openai.requests if _child(body)][-1]))
    assert "From Atlas: Only the current contract." in resumed and "Now Globex's." in resumed
    replayed = _calls([body for body in fake_openai.requests if _parent(body)][-1])
    assert (replayed["first"]["name"], replayed["steer"]["name"]) == ("Task", "MessageSubagent")
    assert json.loads(replayed["steer"]["arguments"]) == {
        "subagent_id": child["id"],
        "message": "Only the current contract.",
    }


@pytest.mark.parametrize("by_id", [True, False])
def test_stopping_a_subagent_does_not_revive_its_parent_for_it(
    fake_openai: FakeOpenAI, rpc: Rpc, by_id: bool
) -> None:
    child = Hold()
    fake_openai.reply(_start("Research Globex.", "globex"), when=_parent)
    fake_openai.reply("Researching Globex.", when=_parent)
    fake_openai.reply(child, "Globex sells gadgets.", when=_child)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Globex")
    child.wait_reached()
    [running] = [t for t in rpc.call("task.list")["tasks"] if t["parent_id"]]
    stop_args: Json = {"subagent_id": running["id"]} if by_id else {"all": True}
    fake_openai.reply(
        ToolCall("StopSubagent", stop_args, call_id="stop"),
        ToolCall("SendToUser", {"content": "Stopped.", "end_turn": True}, call_id="say"),
        when=_parent,
    )
    fake_openai.fallback_reply("Spurious wake.", when=_parent)

    rpc.submit(session, "Stop it")
    child.release()
    time.sleep(0.5)

    listed = rpc.call("task.list")["tasks"]
    [parent] = [t for t in listed if not t["parent_id"]]
    [stopped] = [t for t in listed if t["parent_id"]]
    assert stopped["status"] == "stopped"
    assert (parent["status"], parent["wait_reason"]) == ("completed", None)
    assert len([body for body in fake_openai.requests if _parent(body)]) == 3


def test_four_parallel_subagents_run_concurrently_by_default(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    assert config.execution_policy().active_children == 4
    jobs = ("One", "Two", "Three", "Four")
    holds = {name: Hold() for name in jobs}
    fake_openai.reply(
        *(_start(f"Research {name}.", name.lower()) for name in jobs),
        when=_parent,
    )
    fake_openai.fallback_reply("All four running.", when=_parent)
    for name in jobs:
        fake_openai.reply(
            holds[name],
            f"{name} done.",
            when=lambda body, label=name: (
                _child(body) and f"Research {label}." in prompt_sent(body)
            ),
        )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research all four in parallel")

    try:
        until(lambda: all(hold.reached for hold in holds.values()))
        children = [t for t in rpc.call("task.list")["tasks"] if t["parent_id"]]
        assert len(children) == 4
        assert all(t["status"] == "running" for t in children)
    finally:
        for hold in holds.values():
            hold.release()
    _settled(rpc)


def test_default_active_children_matches_prompt_guidance() -> None:
    from atlas.config import ExecutionPolicy

    assert ExecutionPolicy().active_children == 4


def test_resuming_a_subagent_does_not_burn_children_per_task_quota(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    (isolated_home / "config.yaml").write_text("execution:\n  children_per_task: 1\n")
    fake_openai.reply(_start("Find Acme's renewal date.", "first"), when=_parent)
    answered = Hold()
    fake_openai.reply(answered, "Renewal: 1 March.", when=_child)
    fake_openai.reply("On it.", when=_parent)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Check Acme then Globex")
    answered.wait_reached()
    [first] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    fake_openai.reply(
        _start("Now find Globex's renewal date.", "again", resume=first["id"]),
        _start("Separate fresh worker.", "extra"),
        when=_parent,
    )
    fake_openai.reply("Globex: 1 June.", when=_child)
    fake_openai.fallback_reply("Done.", when=_parent)
    answered.release()
    _settled(rpc)

    assert "error" not in _output(fake_openai, "again")
    assert "child limit" in _output(fake_openai, "extra")["error"]


def test_resuming_an_executor_with_verification_criteria_delivers_the_checks(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(_start("Find Acme's renewal date.", "first"), when=_parent)
    answered = Hold()
    fake_openai.reply(answered, "Renewal: 1 March.", when=_child)
    fake_openai.fallback_reply("Done.", when=_parent)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "When does Acme renew?")
    answered.release()
    rpc.events_until_complete(session_id=session)
    [first] = [task for task in _settled(rpc) if task["parent_id"]]

    criteria = "Quote exact renewal clause\nReport contract filename"
    fake_openai.reply(
        _start(
            "Verify the renewal date against the signed PDF.",
            "again",
            resume=first["id"],
            verification_criteria=criteria,
        ),
        when=_parent,
    )
    fake_openai.reply("Verified: acme-2026.pdf clause 4 says 1 March.", when=_child)
    rpc.submit(session, "Verify it in the signed PDF")
    _settled(rpc)

    resumed = [body for body in fake_openai.requests if _child(body)][-1]
    user_turns = [item for item in conversation(resumed) if item.get("role") == "user"]
    content = user_turns[-1]["content"]
    last_turn = (
        content
        if isinstance(content, str)
        else "\n".join(str(part.get("text", "")) for part in content)
    )
    assert f"<verification_criteria>\n{criteria}\n</verification_criteria>" in last_turn
    assert "Before you finish, run every check above." in last_turn
    assert "error" not in _output(fake_openai, "again")
