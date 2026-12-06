"""While the user's Mac is away (asleep, or Atlas not open on it), no run is offered a tool that
needs it, and each run's Task note says the Mac is offline; once it is back on the line, its runs
are offered those tools again and the note says nothing of it. Live, background runs called
SearchComputerFiles and ListComputerFolder 53 times in two hours against a sleeping Mac
(2026-11-17)."""

import json
from typing import Any

from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent

type Json = dict[str, Any]

OFFLINE = (
    "Rowan's MacBook Pro is offline (asleep, or Atlas isn't open on it), so its files, notes,"
    " messages and apps can't be reached in this run."
)
MAC_TOOLS = ("SearchComputerFiles", "ListComputerFolder")
LOOK_FOR_MAC_TOOLS = ToolCall("GetDynamicTools", {"namespace": "computer"}, call_id="look")


def notes_sent(body: Json) -> str:
    """The Task notes and other developer words a request carried."""
    return "\n".join(
        str(item.get("content")) for item in body["input"] if item.get("role") == "developer"
    )


def tools_found(fake_openai: FakeOpenAI) -> set[str]:
    """The tools the run's look for the Mac's tools listed (another tool's words may name one)."""
    output = next(
        json.loads(item["output"])
        for body in fake_openai.requests
        for item in body["input"]
        if item.get("type") == "function_call_output" and item.get("call_id") == "look"
    )
    return {tool["name"] for tool in output.get("tools", [])}


def a_chat_looks(fake_openai: FakeOpenAI, rpc: Rpc, namespace: str = "computer") -> Json:
    """A chat whose model looks for the Mac's tools in `namespace` (the Files tools', else the
    Mac's apps' `mac`): its first request."""
    before = len(fake_openai.requests)
    fake_openai.reply(ToolCall("GetDynamicTools", {"namespace": namespace}, call_id="look"))
    fake_openai.reply("Done.")
    rpc.submit(rpc.call("session.create")["session_id"], "Find the Acme MSA on my Mac")
    return fake_openai.requests[before]


def test_a_chat_while_the_mac_is_away_finds_no_mac_tool_and_hears_it_is_offline(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files"):
        pass

    first = a_chat_looks(fake_openai, rpc)

    assert not any(name in tools_found(fake_openai) for name in MAC_TOOLS)
    assert OFFLINE in notes_sent(first)


def test_a_mac_app_never_switched_on_stays_findable_while_the_mac_is_away(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files"):
        pass

    a_chat_looks(fake_openai, rpc, "mac")

    assert "SearchIMessages" in tools_found(fake_openai), (
        "the user can still be asked to connect it"
    )


def test_a_chat_while_the_mac_is_on_the_line_finds_its_tools_and_no_offline_line(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files"):
        first = a_chat_looks(fake_openai, rpc)

    assert all(name in tools_found(fake_openai) for name in MAC_TOOLS)
    assert "is offline" not in notes_sent(first)


def _a_subagent(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _a_subagent_looks(fake_openai: FakeOpenAI, rpc: Rpc) -> Json:
    """A chat hands a Subagent a look through the user's files, and the Subagent looks for the
    Mac's tools: its first request."""
    start = {
        "subagent_type": "executor",
        "description": "Acme MSA",
        "prompt": "Find the Acme MSA among the user's files and say what it says on renewal.",
    }
    answered = Hold()
    fake_openai.reply(ToolCall("Task", start))
    fake_openai.reply("Looking into it.")
    fake_openai.reply(answered, LOOK_FOR_MAC_TOOLS, when=_a_subagent)
    fake_openai.reply("Nothing found.", when=_a_subagent)
    fake_openai.reply("Done.")
    chat = rpc.call("session.create")["session_id"]
    rpc.submit(chat, "What does the Acme MSA say on renewal?")
    answered.release()
    rpc.events_until_complete(session_id=chat)
    return next(body for body in fake_openai.requests if _a_subagent(body))


def test_a_subagent_while_the_mac_is_away_finds_no_mac_tool_and_hears_it_is_offline(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files"):
        pass

    child = _a_subagent_looks(fake_openai, rpc)

    assert not any(name in tools_found(fake_openai) for name in MAC_TOOLS)
    assert OFFLINE in notes_sent(child)


def test_a_subagent_while_the_mac_is_on_the_line_finds_its_tools(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files"):
        child = _a_subagent_looks(fake_openai, rpc)

    assert all(name in tools_found(fake_openai) for name in MAC_TOOLS)
    assert "is offline" not in notes_sent(child)


def _back_mid_run(client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, call: ToolCall) -> Json:
    """A chat starts while the Mac is away; the Mac comes back before the model's first call,
    `call`, which the Mac answers with no files: what the call gave back to the model."""
    with mac_on_the_line(client, "mac_files"):
        pass
    started = Hold()
    fake_openai.reply(started, call)
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Find the Acme MSA on my Mac"})
    started.wait_reached()
    with mac_on_the_line(client, "mac_files") as mac:
        started.release()
        mac.answer(mac.next_ask(), {"files": [], "more": False, "walked": False})
        rpc.events_until_complete(session_id=session_id)
    return next(
        json.loads(item["output"])
        for body in fake_openai.requests
        for item in body["input"]
        if item.get("type") == "function_call_output" and item.get("call_id") == call.call_id
    )


def test_a_mac_tool_left_out_while_the_mac_was_away_runs_once_the_mac_is_back(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    search = ToolCall("SearchComputerFiles", {"words": "Acme MSA"}, call_id="search")

    found = _back_mid_run(client, rpc, fake_openai, search)

    assert found["files"] == [] and found["computer"] == "Rowan's MacBook Pro", found


def test_a_mac_tool_left_out_while_the_mac_was_away_runs_from_the_catalog_once_it_is_back(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    named = {
        "namespace": "computer",
        "toolName": "SearchComputerFiles",
        "arguments": {"words": "Acme"},
    }
    search = ToolCall("CallDynamicTool", named, call_id="search")

    found = _back_mid_run(client, rpc, fake_openai, search)

    assert found["files"] == [] and found["computer"] == "Rowan's MacBook Pro", found
