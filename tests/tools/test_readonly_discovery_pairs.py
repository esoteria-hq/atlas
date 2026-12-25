"""Discovery tools whose runner is withheld never appear in a Subagent manifest, and provider
method search only points at its runner when that runner is offered in the run."""

import asyncio
import json
from collections.abc import Awaitable
from contextlib import closing
from pathlib import Path

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import db
from atlas.tools import any_product
from atlas.tools.call_refusals import subagent_manifest
from atlas.tools.registry import (
    BACKGROUND_TYPES,
    SUBAGENT_TYPES,
    CatalogContext,
    Handler,
    JsonObject,
    ToolContext,
    registered_names,
)

DISCOVERY_RUNNER_PAIRS: tuple[tuple[str, str], ...] = (
    ("SearchGoogleMethods", "RunGoogleMethod"),
    ("SearchMicrosoftMethods", "RunMicrosoftMethod"),
    ("SearchAppActions", "RunAppAction"),
    ("SearchInstantlyMethods", "RunInstantlyMethod"),
)


@pytest.mark.parametrize("subagent_type", [*SUBAGENT_TYPES, *BACKGROUND_TYPES])
@pytest.mark.parametrize("readonly", [False, True])
def test_no_manifest_offers_discovery_tool_without_its_runner(
    subagent_type: str, readonly: bool
) -> None:
    manifest = subagent_manifest(
        subagent_type,  # pyright: ignore[reportArgumentType] - parametrized over Literal values
        readonly=readonly,
    )

    orphaned = [
        (search, runner)
        for search, runner in DISCOVERY_RUNNER_PAIRS
        if search in manifest.gives and runner not in manifest.gives
    ]
    assert orphaned == [], f"{subagent_type} (readonly={readonly}) grants orphaned {orphaned}"

    placed = [
        tool for group in (manifest.gives, *(w.tools for w in manifest.withheld)) for tool in group
    ]
    assert sorted(placed) == sorted(registered_names())


@pytest.mark.parametrize("readonly", [False, True])
def test_proactive_researcher_withholds_all_discovery_and_runner_pairs(readonly: bool) -> None:
    manifest = subagent_manifest("proactiveResearcher", readonly=readonly)

    for search, runner in DISCOVERY_RUNNER_PAIRS:
        assert search not in manifest.gives
        assert runner not in manifest.gives
        assert manifest.reason(search)
        assert manifest.reason(runner)


@pytest.mark.parametrize("subagent_type", ["executor", "knowledgeWork"])
def test_writable_work_subagents_keep_work_discovery_and_runner_pairs(
    subagent_type: str,
) -> None:
    manifest = subagent_manifest(
        subagent_type,  # pyright: ignore[reportArgumentType] - parametrized over Literal values
        readonly=False,
    )

    for search, runner in (
        ("SearchGoogleMethods", "RunGoogleMethod"),
        ("SearchMicrosoftMethods", "RunMicrosoftMethod"),
        ("SearchAppActions", "RunAppAction"),
    ):
        assert search in manifest.gives
        assert runner in manifest.gives


@pytest.mark.parametrize("subagent_type", ["executor", "knowledgeWork", "clone"])
def test_readonly_work_subagents_withhold_discovery_and_runner_pairs(
    subagent_type: str,
) -> None:
    manifest = subagent_manifest(
        subagent_type,  # pyright: ignore[reportArgumentType] - parametrized over Literal values
        readonly=True,
    )

    for search, runner in DISCOVERY_RUNNER_PAIRS:
        assert search not in manifest.gives
        assert runner not in manifest.gives
        assert manifest.reason(search)


def _invoke(handler: Handler, args: JsonObject, context: ToolContext) -> JsonObject:
    async def run() -> str:
        output: str | Awaitable[str] = handler(args, context)
        return output if isinstance(output, str) else await output

    return json.loads(asyncio.run(run()))


@pytest.mark.parametrize(
    ("provider", "search_tool", "runner_tool", "query"),
    [
        ("google", "SearchGoogleMethods", "RunGoogleMethod", "calendar events"),
        ("microsoft", "SearchMicrosoftMethods", "RunMicrosoftMethod", "Teams chat messages"),
    ],
)
def test_search_tool_message_reflects_runner_availability(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    search_tool: str,
    runner_tool: str,
    query: str,
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    handler = any_product._search_tool(provider)  # pyright: ignore[reportPrivateUsage] - test exercises provider search handler directly
    with closing(db.connect()) as database:
        with_runner = ToolContext(
            "s-1",
            MemoryStore(),
            database,
            catalog=CatalogContext(offered=frozenset({search_tool, runner_tool})),
        )
        without_runner = ToolContext(
            "s-1",
            MemoryStore(),
            database,
            catalog=CatalogContext(offered=frozenset({search_tool})),
        )
        available = _invoke(handler, {"query": query}, with_runner)
        unavailable = _invoke(handler, {"query": query}, without_runner)

    assert available["methods"]
    assert available["message"] == (
        f"Found {len(available['methods'])} methods. Call one with {runner_tool}."
    )
    assert unavailable["methods"]
    assert unavailable["message"] == (
        f"Found {len(unavailable['methods'])} methods. {runner_tool} is not available in this run."
    )
    assert "Call one with" not in unavailable["message"]
