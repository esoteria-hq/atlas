"""A Skill search offers a Subagent-only skill to the runs whose prompt lists it, a Subagent's
and a Round's, and to no other."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import cast

from atlas.store.run_kind import Run
from atlas.tools.registry import ToolContext
from atlas.tools.skills import view
from atlas.tools.tool_context import CatalogContext, RunContext, ServiceContext
from atlas.tools.toolsets import tools_in
from tests.api.tool_runs import skill_names


def _found(run: Run) -> list[str]:
    context = SimpleNamespace(
        run_state=RunContext(),
        catalog=CatalogContext(offered=frozenset(tools_in("chat"))),
        services=ServiceContext(),
        run=run,
    )
    said = asyncio.run(view({"query": "slides executor"}, cast(ToolContext, context)))
    return skill_names(json.loads(said)["matches"])


def test_a_subagent_only_skill_is_found_where_it_is_listed(isolated_home: Path) -> None:
    assert "slides-executor" in _found(Run(subagent=True, subagent_type="knowledgeWork"))
    assert "slides-executor" in _found(Run(trigger="round"))
    assert "slides-executor" not in _found(Run(trigger="chat"))
