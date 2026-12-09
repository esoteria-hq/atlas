"""General execution surfaces load provider procedures without acquiring new capabilities."""

import asyncio
import json
from contextlib import closing

import pytest

from atlas.api.connectors import connectors
from atlas.apps import APPS
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.registry import ToolContext, assemble_tools, capability_names, dispatch
from atlas.tools.tool_context import CatalogContext


@pytest.mark.parametrize("toolset", ["chat", "child", "compose", "routine"])
def test_every_current_connector_guide_loads_in_general_runs(toolset: str) -> None:
    tools, catalog = assemble_tools(toolset)
    offered = capability_names(tools, catalog)
    with closing(connect()) as database:
        context = ToolContext(
            "connector-guides",
            MemoryStore(),
            database,
            catalog=CatalogContext(offered=offered, tool_catalog=catalog),
        )
        for name in ("using-connected-apps", "using-custom-mcp"):
            result = asyncio.run(
                dispatch("Skill", json.dumps({"name": name}), context, offered=offered)
            )
            assert result.ok, (toolset, name, result.output)
        for category in (
            "automation",
            "communications",
            "data",
            "design",
            "engineering",
            "productivity",
            "research",
            "sales",
        ):
            name = "using-hosted-mcp-" + category
            result = asyncio.run(
                dispatch("Skill", json.dumps({"name": name}), context, offered=offered)
            )
            assert result.ok, (toolset, name, result.output)
        for connector in connectors():
            name = "using-" + connector.id.replace("_", "-")
            result = asyncio.run(
                dispatch("Skill", json.dumps({"name": name}), context, offered=offered)
            )
            assert result.ok, (toolset, name, result.output)
            body = json.loads(result.output)
            assert body["content"]
            assert "references/workflows.md" in body["files"]
        assert context.catalog.offered == offered


def test_loading_a_guide_does_not_add_tools_to_a_narrowed_helper() -> None:
    tools, catalog = assemble_tools("child", {"Skill"})
    offered = capability_names(tools, catalog)
    with closing(connect()) as database:
        context = ToolContext(
            "narrowed-helper",
            MemoryStore(),
            database,
            catalog=CatalogContext(offered=offered, tool_catalog=catalog),
        )
        loaded = asyncio.run(dispatch("Skill", '{"name":"using-notion"}', context, offered=offered))
        assert loaded.ok
        refused = asyncio.run(
            dispatch("SearchNotion", '{"query":"Acme"}', context, offered=offered)
        )
        assert not refused.ok
        assert "does not exist" in json.loads(refused.output)["error"]


@pytest.mark.parametrize("toolset", ["chat", "child", "compose", "routine"])
def test_legacy_disabled_connectors_have_guides_without_becoming_discoverable(toolset: str) -> None:
    tools, catalog = assemble_tools(toolset)
    offered = capability_names(tools, catalog)
    with closing(connect()) as database:
        context = ToolContext(
            "disabled-connector-guides",
            MemoryStore(),
            database,
            catalog=CatalogContext(offered=offered, tool_catalog=catalog),
        )
        for app in APPS:
            if app.switched_off is None:
                continue
            result = asyncio.run(
                dispatch(
                    "Skill",
                    json.dumps({"name": "using-" + app.id.replace("_", "-")}),
                    context,
                    offered=offered,
                )
            )
            assert result.ok, (app.id, result.output)
            refused = asyncio.run(
                dispatch(
                    "SearchAppActions",
                    json.dumps({"app": app.id, "query": "search"}),
                    context,
                    offered=offered,
                )
            )
            assert not refused.ok, (app.id, refused.output)
            assert json.loads(refused.output)["error"].startswith("No app is called " + app.id)
