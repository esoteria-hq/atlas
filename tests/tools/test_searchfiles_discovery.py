"""`SearchFiles` stays discoverable in namespace `atlas` rather than eagerly sent to `child`
subagents when no cloud computer is configured."""

import asyncio
import json
from contextlib import closing
from datetime import UTC, datetime

import pytest
from pydantic import SecretStr

from atlas import config
from atlas.harness import frozen_prompt
from atlas.memory.store import MemoryStore
from atlas.model_providers import ServerModel
from atlas.store import model_keys, saved_results, sessions, tasks
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog
from atlas.store.saved_results import saved_path
from atlas.tools.discovery import CHAT_ALWAYS_SENT, defined
from atlas.tools.discovery_tools import get_dynamic_tools
from atlas.tools.registry import (
    CALL_DYNAMIC_TOOL,
    GET_DYNAMIC_TOOLS,
    JsonObject,
    ToolContext,
    assemble_tools,
    capability_names,
    dispatch,
    subagent_manifest,
)
from atlas.tools.tool_context import CatalogContext, DecisionContext, RunContext
from tests.api.cloud_computers import name_cloud_computer

STARTED = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)
LOCAL_SERVER = ServerModel("http://127.0.0.1:11434/v1", window=65_536, acts=True, sees=False)


def test_child_without_cloud_computer_leaves_search_files_in_dynamic_catalog() -> None:
    assert not config.has_cloud_computer()

    tools, catalog = assemble_tools("child")
    eager_names = {tool["name"] for tool in tools}
    catalog_names = {tool["name"] for tool in catalog}

    assert "SearchFiles" not in eager_names
    assert {GET_DYNAMIC_TOOLS, CALL_DYNAMIC_TOOL} <= eager_names
    assert "SearchFiles" in catalog_names
    assert "SearchFiles" in capability_names(tools, catalog)


def test_child_with_cloud_computer_keeps_search_files_eager() -> None:
    name_cloud_computer()

    tools, catalog = assemble_tools("child")

    assert "SearchFiles" in {tool["name"] for tool in tools}
    assert "SearchFiles" in {tool["name"] for tool in catalog}


@pytest.mark.parametrize("slim", [False, True], ids=["full", "slim"])
def test_frozen_child_executor_without_cloud_computer_omits_eager_search_files(
    slim: bool,
) -> None:
    assert not config.has_cloud_computer()
    with closing(connect()) as database:
        if slim:
            model_keys.save(
                database,
                "model-server",
                "qwen3:8b",
                SecretStr(""),
                now=STARTED.timestamp(),
                server=LOCAL_SERVER,
            )
        session_id = "child-slim" if slim else "child-full"
        prompt, tools = frozen_prompt.frozen(
            database,
            session_id,
            trigger="job",
            toolset="child",
            instructions="Search the user's Google Drive for Q4 revenue.",
            now=STARTED,
            zone=None,
            surface=None,
            model="deepseek-flash",
            parent_id="parent-1",
            subagent=("executor", False),
        )
        allowed = subagent_manifest("executor").gives
        prompt, tools, catalog = frozen_prompt.narrowed(
            database,
            session_id,
            (prompt, tools, frozen_tool_catalog(database, session_id)),
            allowed,
            lambda sid: frozen_prompt.rebuilt(
                database,
                sid,
                model="deepseek-flash",
                parent_id="parent-1",
                subagent=("executor", False),
            ),
        )

        eager_names = {tool["name"] for tool in tools}
        catalog_names = {tool["name"] for tool in catalog}
        assert "SearchFiles" not in eager_names
        assert {GET_DYNAMIC_TOOLS, CALL_DYNAMIC_TOOL} <= eager_names
        assert "SearchFiles" in catalog_names

        prompt_again, tools_again = frozen_prompt.frozen(
            database,
            session_id,
            trigger="job",
            toolset="child",
            instructions="Search the user's Google Drive for Q4 revenue.",
            now=STARTED,
            zone=None,
            surface=None,
            model="deepseek-flash",
            parent_id="parent-1",
            subagent=("executor", False),
        )
        assert prompt_again == prompt
        assert tools_again == tools


def test_child_without_cloud_computer_still_discovers_and_runs_search_files_on_saved() -> None:
    assert not config.has_cloud_computer()
    with closing(connect()) as database:
        prompt, tools = frozen_prompt.frozen(
            database,
            "child-saved",
            trigger="job",
            toolset="child",
            instructions="Find the needle in saved results.",
            now=STARTED,
            zone=None,
            surface=None,
            model="deepseek-flash",
            parent_id="parent-1",
            subagent=("executor", False),
        )
        allowed = subagent_manifest("executor").gives
        _, tools, catalog = frozen_prompt.narrowed(
            database,
            "child-saved",
            (prompt, tools, frozen_tool_catalog(database, "child-saved")),
            allowed,
            lambda sid: frozen_prompt.rebuilt(
                database,
                sid,
                model="deepseek-flash",
                parent_id="parent-1",
                subagent=("executor", False),
            ),
        )
        sessions.create_session(
            database,
            "parent-session",
            source="chat",
            model="deepseek-flash",
            now=STARTED.timestamp(),
        )
        parent_msg = sessions.add_message(
            database,
            "parent-session",
            sessions.Message("user", "Check saved"),
            now=STARTED.timestamp(),
        )
        parent_task = tasks.begin(
            database,
            session_id="parent-session",
            message_id=parent_msg,
            instruction="Check saved",
            trigger="chat",
            toolset="chat",
            owner="runner",
            now=STARTED.timestamp(),
        )
        message_id = sessions.add_message(
            database,
            "child-saved",
            sessions.Message("user", "Find needle"),
            now=STARTED.timestamp(),
        )
        task = tasks.begin(
            database,
            session_id="child-saved",
            message_id=message_id,
            instruction="Find the needle in saved results.",
            trigger="job",
            toolset="child",
            owner="runner",
            now=STARTED.timestamp(),
            parent_id=parent_task.id,
            subagent_type="executor",
        )

        async def authorize(_name: str, _args: JsonObject, _ctx: ToolContext) -> str | None:
            return None

        offered = capability_names(tools, catalog)
        context = ToolContext(
            session_id="child-saved",
            memory=MemoryStore(),
            database=database,
            clock=lambda: STARTED,
            run_state=RunContext(trigger="job", tool_call_id="call-1", task=task),
            catalog=CatalogContext(tool_catalog=catalog, offered=offered),
            decision=DecisionContext(authorize=authorize),
        )

        atlas_ns = json.loads(get_dynamic_tools({"namespace": "atlas"}, context))
        atlas_tool_names = {tool["name"] for tool in atlas_ns["tools"]}
        assert "SearchFiles" in atlas_tool_names

        saved = saved_results.save(
            "child-saved", "notes", "Q4 revenue needle 42", now=STARTED.timestamp()
        )
        outcome = asyncio.run(
            dispatch(
                CALL_DYNAMIC_TOOL,
                json.dumps(
                    {
                        "namespace": "atlas",
                        "toolName": "SearchFiles",
                        "arguments": {"pattern": "needle", "path": saved_path(saved.name)},
                    }
                ),
                context,
                offered=offered,
            )
        )
        result = json.loads(outcome.output)
        assert "error" not in result
        assert any("needle 42" in match["lines"] for match in result["matches"])

        missing = asyncio.run(dispatch("SearchDrive", "{}", context, offered=offered))
        assert "SearchFiles" not in missing.output


def test_defined_static_contract_is_unchanged() -> None:
    assert "SearchFiles" not in CHAT_ALWAYS_SENT
    assert "SearchFiles" in defined("child", "slim")
