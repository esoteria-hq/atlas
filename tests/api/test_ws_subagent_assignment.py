"""Atlas starts a typed Subagent with a short title and a self-contained prompt, as Grok Bot's
`Task` does; the engine adds where the work came from."""

import json
import time

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _children(rpc: Rpc) -> list[Json]:
    return [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]


def test_the_starting_tool_asks_for_a_title_a_prompt_and_a_type(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    name_cloud_computer()
    fake_openai.reply("Hello.")
    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    start = next(t for t in fake_openai.requests[-1]["tools"] if t["name"] == "Task")
    parameters = start["parameters"]
    assert set(parameters["required"]) == {"description", "prompt", "subagent_type"}
    assert {"executor", "computerUse"} <= set(parameters["properties"]["subagent_type"]["enum"])
    assert not {"job", "bring_back", "tools"} & set(parameters["properties"])
    assert "It cannot see this conversation or the user." in start["description"]
    # A chat describes the types once, in its <available_subagent_types>.
    assert "- executor: Your workhorse" not in start["description"]
    assert "listed in <available_subagent_types>" in start["description"]
    assert "- executor: Your workhorse" in prompt_sent(fake_openai.requests[-1])
    names = {tool["name"] for tool in fake_openai.requests[-1]["tools"]}
    assert "subagent_spawn" not in names


def test_a_subagent_works_from_its_prompt_and_where_the_work_came_from(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    prompt = (
        "Find Acme's renewal date on acme.com. The user wants answers in Spanish. Report the "
        "date and the page it came from."
    )
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Acme's renewal", "prompt": prompt},
        )
    )
    fake_openai.reply("Looking into Acme's renewal.")
    answered = Hold()
    fake_openai.reply(answered, "Renewal: 1 March, from acme.com/terms.", when=_child)
    fake_openai.reply("Acme renews on 1 March.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Find out when Acme renews, in Spanish")
    answered.release()
    rpc.events_until_complete(session_id=session)

    child_request = next(r for r in fake_openai.requests if _child(r))
    assert prompt in prompt_sent(child_request)
    assert "Find out when Acme renews, in Spanish" in prompt_sent(child_request)
    [child] = _children(rpc)
    assert (child["subagent_type"], child["description"]) == ("executor", "Acme's renewal")
    assert child["instruction"] == prompt


def test_a_start_without_a_prompt_title_or_known_type_is_refused_and_starts_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Acme's renewal"},
            call_id="no-prompt",
        ),
        ToolCall(
            "Task",
            {"subagent_type": "executor", "prompt": "Find Acme's renewal date"},
            call_id="no-title",
        ),
        ToolCall(
            "Task",
            {"subagent_type": "helper", "description": "Acme", "prompt": "Find it"},
            call_id="no-type",
        ),
    )
    fake_openai.reply("I'll do it myself.")
    rpc.submit(rpc.call("session.create")["session_id"], "When does Acme renew?")

    outputs = [json.loads(item["output"]) for item in conversation(fake_openai.requests[-1])[-3:]]
    assert all("error" in output for output in outputs)
    assert "prompt" in outputs[0]["error"]
    assert "title" in outputs[1]["error"]
    assert "subagent_type" in outputs[2]["error"]
    assert _children(rpc) == []


def test_a_readonly_executor_gets_no_changing_tool_and_is_told_so(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from contextlib import closing

    from atlas.store import devices
    from atlas.store.db import connect

    # A computer with Commands on, so the executor gets Shell (issue 74).
    with closing(connect()) as database:
        devices.seen(
            database,
            "mac-1",
            name="Studio Mac",
            platform="macos",
            connectors=["mac_commands"],
            now=time.time(),
        )
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Acme's renewal",
                "prompt": "Find Acme's renewal date and report it.",
                "readonly": True,
            },
        ),
        ToolCall(
            "Task",
            {
                "subagent_type": "computerUse",
                "description": "Acme's site",
                "prompt": "Open acme.com and report its heading.",
                "readonly": True,
            },
            call_id="readonly-browser",
        ),
    )
    fake_openai.reply("Renewal: 1 March.", when=_child)
    fake_openai.fallback_reply(
        "Acme renews on 1 March.", when=lambda body: not _child(body) and not is_side_call(body)
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "When does Acme renew? Don't change anything.")
    deadline = time.monotonic() + HANG_GUARD
    listed = rpc.call("task.list")["tasks"]
    while not all(task["status"] == "completed" for task in listed):
        assert time.monotonic() < deadline, [(t["status"], t["wait_reason"]) for t in listed]
        time.sleep(0.05)
        listed = rpc.call("task.list")["tasks"]

    child = next(r for r in fake_openai.requests if _child(r))
    names = {tool["name"] for tool in child["tools"]}
    assert "SearchEmailThreads" in names
    assert not names & {"EditCrmRecord", "EditCalendarEvent", "SaveEmailDraft"}
    # Grok Bot's readonly executor keeps Shell, told to modify nothing.
    assert "Shell" in names
    assert "Operate in readonly mode: do not modify anything." in prompt_sent(child)
    # Grok Bot's readonly executor keeps the irreversible actions; Atlas's ordinary edits go.
    assert "## Irreversible and externally visible actions" in prompt_sent(child)
    assert "An ordinary edit the user asked for" not in prompt_sent(child)
    refused = next(
        json.loads(item["output"])
        for body in fake_openai.requests
        for item in conversation(body)
        if item.get("call_id") == "readonly-browser" and item["type"] == "function_call_output"
    )
    assert "Only an executor is started readonly." in refused["error"]
    assert len(_children(rpc)) == 1


def _result(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return next(
        json.loads(item["output"])
        for body in fake_openai.requests
        for item in conversation(body)
        if item.get("call_id") == call_id and item["type"] == "function_call_output"
    )


def test_an_assignment_naming_a_tool_the_subagent_lacks_tells_atlas_to_do_that_step_itself(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Grok Bot's dispatch notice: a tool the parent has, named in the prompt, that the type lacks.
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Acme renewal email",
                "prompt": "Read the contract, then send Dana the renewal email with SendEmail.",
            },
            call_id="names-send",
        ),
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Acme contract summary",
                "prompt": "Read the contract and summarise its renewal terms.",
            },
            call_id="names-none",
        ),
    )
    fake_openai.reply("Working on both.")
    # Each Subagent reports after Atlas's turn ended, one at a time, so each wakes one report:
    # one that ends before Atlas's next call is told in that call instead.
    first, second = Hold(), Hold()
    fake_openai.reply(first, "Done.", when=_child)
    fake_openai.reply(second, "Done.", when=_child)
    fake_openai.reply("One is done.")
    fake_openai.reply("Both are done.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Handle the Acme renewal")
    first.release()
    rpc.events_until_complete(session_id=session)
    second.release()
    rpc.events_until_complete(session_id=session)

    notice = _result(fake_openai, "names-send")["notice"]
    assert notice.startswith(
        "This assignment names SendEmail, which the executor Subagent does not have, so it "
        "cannot do those steps."
    )
    assert "\n- SendEmail: Messages under the user's name need the approval" in notice
    assert notice.endswith("The Subagent still runs and reports back on the rest.")
    # "Read" is a word, not a tool's name: only names shaped like SendEmail count.
    assert "notice" not in _result(fake_openai, "names-none")
