"""A Skill search offers a Subagent-only skill to the runs whose prompt lists it, a Subagent's and a
Round's, and to no other, so a run's skill list and its search agree (PR #262's re-review: the
Round's prompt listed slides-executor, which its own search hid)."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import cast

from atlas.store.run_kind import Run
from atlas.tools.registry import ToolContext
from atlas.tools.skills import view
from atlas.tools.toolsets import tools_in
from tests.api.tool_runs import skill_names


def _found(run: Run) -> list[str]:
    context = SimpleNamespace(
        task=None,
        skill_refresh={},
        skill_roots=[],
        cloud_computer=None,
        offered=frozenset(tools_in("chat")),
        run=run,
    )
    said = asyncio.run(view({"query": "slides executor"}, cast(ToolContext, context)))
    return skill_names(json.loads(said)["matches"])


def test_a_subagent_only_skill_is_found_where_it_is_listed(isolated_home: Path) -> None:
    assert "slides-executor" in _found(Run(subagent=True, subagent_type="knowledgeWork"))
    assert "slides-executor" in _found(Run(trigger="round"))
    assert "slides-executor" not in _found(Run(trigger="chat"))
