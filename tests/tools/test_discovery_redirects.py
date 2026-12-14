"""GetDynamicTools redirects app and product aliases to their permitted namespace instead of a
dead-end not_permitted error, without ever granting tools outside the execution's catalog."""

import json
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from atlas.harness.prompt import build_system_prompt
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.discovery_tools import get_dynamic_tools
from atlas.tools.registry import ToolContext, definitions, subagent_manifest
from atlas.tools.tool_context import CatalogContext, RunContext
from tests.api.cloud_computers import name_cloud_computer
from tests.harness.run_kinds import kind


def _context(toolset: str, keep: Callable[[str], bool] = lambda _: True) -> Iterator[ToolContext]:
    name_cloud_computer()
    catalog = [tool for tool in definitions(toolset) if keep(tool["name"])]
    with closing(connect()) as database:
        yield ToolContext(
            "redirects",
            MemoryStore(),
            database,
            run_state=RunContext(trigger="chat"),
            catalog=CatalogContext(
                tool_catalog=catalog, offered=frozenset(tool["name"] for tool in catalog)
            ),
        )


@pytest.fixture
def executor() -> Iterator[ToolContext]:
    gives = subagent_manifest("executor").gives
    yield from _context("child", lambda name: name in gives)


@pytest.fixture
def computer_use() -> Iterator[ToolContext]:
    gives = subagent_manifest("computerUse").gives
    yield from _context("child", lambda name: name in gives)


@pytest.fixture
def chat() -> Iterator[ToolContext]:
    yield from _context("chat")


@pytest.mark.parametrize(
    ("alias", "app_id"), [("salesforce", "salesforce"), ("hubspot", "hubspot")]
)
def test_app_namespace_redirects_to_apps_tools_with_next_step_note(
    alias: str, app_id: str, executor: ToolContext, chat: ToolContext
) -> None:
    result = json.loads(get_dynamic_tools({"namespace": alias}, executor))

    assert result.get("category") != "not_permitted"
    assert result["namespace"] == "apps"
    names = {tool["name"] for tool in result["tools"]}
    assert {"SearchAppActions", "RunAppAction"} <= names
    assert f"app='{app_id}'" in result["note"]
    assert "SearchAppActions" in result["note"]
    assert "RunAppAction" in result["note"]

    chat_result = json.loads(get_dynamic_tools({"namespace": alias}, chat))
    chat_names = {tool["name"] for tool in chat_result["tools"]}
    assert {"SearchAppActions", "RunAppAction", "EditCrmRecord"} <= chat_names
    assert "EditCrmRecord" in chat_result["note"]


@pytest.mark.parametrize(
    ("alias", "target", "expected_tool"),
    [
        ("drive", "google", "SearchConnectedFiles"),
        ("sheets", "google", "RunGoogleMethod"),
        ("gmail", "email", "SearchEmailThreads"),
    ],
)
def test_product_alias_redirects_to_its_real_namespace(
    alias: str, target: str, expected_tool: str, executor: ToolContext
) -> None:
    result = json.loads(get_dynamic_tools({"namespace": alias}, executor))

    assert result.get("category") != "not_permitted"
    assert result["namespace"] == target
    names = {tool["name"] for tool in result["tools"]}
    assert expected_tool in names
    assert target in result["note"]


def test_pattern_matching_an_apps_table_app_surfaces_apps_tools(executor: ToolContext) -> None:
    result = json.loads(get_dynamic_tools({"pattern": "salesforce"}, executor))

    names = {tool["name"] for tool in result["tools"]}
    assert {"SearchAppActions", "RunAppAction"} <= names
    assert "SearchAppActions" in result["note"]


def test_pattern_with_app_namespace_redirects_instead_of_empty(executor: ToolContext) -> None:
    result = json.loads(
        get_dynamic_tools({"namespace": "salesforce", "pattern": "account"}, executor)
    )

    assert result["namespace"] == "apps"
    names = {tool["name"] for tool in result["tools"]}
    assert {"SearchAppActions", "RunAppAction"} <= names
    assert "app='salesforce'" in result["note"]


def test_app_redirect_never_grants_tools_missing_from_catalog(computer_use: ToolContext) -> None:
    result = json.loads(get_dynamic_tools({"namespace": "salesforce"}, computer_use))

    assert result["category"] == "not_permitted"


def test_unknown_namespace_still_returns_not_permitted(executor: ToolContext) -> None:
    result = json.loads(get_dynamic_tools({"namespace": "totally_unknown_ns"}, executor))

    assert result["category"] == "not_permitted"


def test_executor_prompt_names_apps_namespace_only_when_it_holds_apps_tools() -> None:
    started = datetime(2026, 11, 4, 9, 30, tzinfo=UTC)
    exec_names = {*subagent_manifest("executor").gives, "GetDynamicTools", "CallDynamicTool"}
    exec_prompt = build_system_prompt(
        kind=kind("child", "executor", subagent=True),
        trigger="job",
        model="deepseek-flash",
        started_at=started,
        zone=ZoneInfo("UTC"),
        tool_names=exec_names,
        instructions="Check Salesforce.",
    )
    assert "SearchAppActions" in exec_prompt
    assert "RunAppAction" in exec_prompt
    assert "Salesforce" in exec_prompt

    cu_names = {*subagent_manifest("computerUse").gives, "GetDynamicTools", "CallDynamicTool"}
    cu_prompt = build_system_prompt(
        kind=kind("child", "computerUse", subagent=True),
        trigger="job",
        model="deepseek-flash",
        started_at=started,
        zone=ZoneInfo("UTC"),
        tool_names=cu_names,
        instructions="Open a page.",
    )
    assert "SearchAppActions" not in cu_prompt
