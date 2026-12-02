"""Sessions begun before the file tools: they keep the tools they were given, so the Drive tools'
old names still answer them, and a long result there keeps its start without pointing at
read_file, which those sessions don't have. A chat an older engine pinned under its own names
takes its whole toolset back; a Subagent keeps its narrowing."""

import time
from contextlib import closing
from typing import Any

import pytest

from atlas.integrations.tavily import KEY_NAME
from atlas.store import saved_results
from atlas.store.db import connect
from atlas.store.frozen_prompts import freeze_tool_catalog, freeze_tools, frozen_tools
from atlas.tools.registry import definitions
from tests.api.rpc import Rpc
from tests.api.test_ws_web import ask
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.fake_tavily import KEY, FakeTavily
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


def _old_session(fake_openai: FakeOpenAI, rpc: Rpc, tools: list[dict[str, Any]]) -> str:
    """A session whose first run pinned `tools`, as one begun before the file tools did."""
    fake_openai.reply("Hi.")
    session_id: str = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Hi")
    with closing(connect()) as connection:
        freeze_tools(connection, session_id, tools)
        freeze_tool_catalog(connection, session_id, [])
    return session_id


def _tool(name: str) -> dict[str, Any]:
    return {"type": "function", "name": name, "description": name, "parameters": {}}


def test_the_drive_tools_old_names_still_answer_a_session_given_them(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _old_session(fake_openai, rpc, [_tool("files_search"), _tool("file_read")])

    searched = ask(fake_openai, rpc, session_id, "files_search", {"query": "contract"})
    read = ask(fake_openai, rpc, session_id, "file_read", {"file_id": "d1"})

    # They reach the Drive tools, which say nothing is connected, rather than "does not exist".
    assert searched["error"].startswith("No files are connected.")
    assert read["error"].startswith("No Google or Microsoft account is connected for files.")


def test_no_new_session_is_offered_the_old_names(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    names = {tool["name"] for tool in definitions("chat")}

    assert "SearchConnectedFiles" in names
    assert not names & {"files_search", "file_read"}


def test_a_session_without_read_file_keeps_a_long_pages_start_and_saves_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KEY_NAME, KEY)
    report = "\n".join(f"Line {n}: revenue grew." for n in range(2_000))
    fake_tavily.page("https://acme.com/annual-report", report)
    session_id = _old_session(fake_openai, rpc, [_tool("WebFetch")])

    extracted = ask(
        fake_openai, rpc, session_id, "WebFetch", {"urls": ["https://acme.com/annual-report"]}
    )

    (page,) = extracted["pages"]
    assert report.startswith(page["text"])
    assert "saved_as" not in page
    assert page["note"].endswith(
        "This chat began before Atlas kept long results whole, so it can't open the rest: ask"
        " for less, or ask again in a new chat."
    )
    assert saved_results.names(session_id) == []


def _offered(body: dict[str, Any]) -> tuple[set[str], str]:
    """The tools a request sends, and the catalog its prompt lists."""
    catalog = prompt_sent(body).partition("<dynamic_tool_catalog>")[2]
    return {tool["name"] for tool in body["tools"]}, catalog.partition("</dynamic_tool_catalog>")[0]


def test_a_chat_an_older_engine_pinned_with_few_tools_gets_its_whole_toolset_back(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hi.")
    session_id: str = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Hi")
    first = _offered(fake_openai.requests[-1])
    # As an engine rolled back past this one leaves it: the few tools both know, under the
    # older engine's names, and no catalog.
    with closing(connect()) as connection:
        kept = [t for t in frozen_tools(connection, session_id) if t["name"] == "SendToUser"]
        freeze_tools(connection, session_id, [*kept, _tool("feed_read")])
        freeze_tool_catalog(connection, session_id, [])

    fake_openai.reply("Hello again.")
    rpc.submit(session_id, "Hi again")

    assert _offered(fake_openai.requests[-1]) == first


def test_a_subagent_pinned_with_an_old_name_keeps_its_narrowing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    def child(body: dict[str, Any]) -> bool:
        return "Your assignment:" in prompt_sent(body)

    def parent(body: dict[str, Any]) -> bool:
        return not child(body) and not is_side_call(body)

    def start(prompt: str, **more: object) -> ToolCall:
        task = {"subagent_type": "executor", "description": "Renewals", "prompt": prompt}
        return ToolCall("Task", {**task, **more})

    fake_openai.reply(start("Find Acme's renewal date."), when=parent)
    answered = Hold()
    fake_openai.reply(answered, "Renewal: 1 March.", when=child)
    fake_openai.fallback_reply("Done.", when=parent)
    session_id: str = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "When does Acme renew?")
    answered.release()
    rpc.events_until_complete(session_id=session_id)
    first = _subagent(rpc)
    with closing(connect()) as connection:
        kept = frozen_tools(connection, first["session_id"])[:3]
        freeze_tools(connection, first["session_id"], [*kept, _tool("feed_read")])
        freeze_tool_catalog(connection, first["session_id"], [])

    fake_openai.reply(start("And Globex's?", resume=first["id"]), when=parent)
    fake_openai.reply("Globex: 1 June.", when=child)
    rpc.submit(session_id, "And Globex?")
    _subagent(rpc)

    offered, _ = _offered([body for body in fake_openai.requests if child(body)][-1])
    assert offered == {*(tool["name"] for tool in kept), "GetDynamicTools", "CallDynamicTool"}


def _subagent(rpc: Rpc) -> dict[str, Any]:
    """The chat's Subagent, once every task has finished."""
    deadline = time.monotonic() + HANG_GUARD
    listed = rpc.call("task.list")["tasks"]
    while not all(task["status"] == "completed" for task in listed):
        assert time.monotonic() < deadline, [(t["status"], t["wait_reason"]) for t in listed]
        time.sleep(0.05)
        listed = rpc.call("task.list")["tasks"]
    return [task for task in listed if task["parent_id"]][-1]
