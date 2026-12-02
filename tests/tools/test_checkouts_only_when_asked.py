"""Checking a Repository out and pushing it come only where the user can ask for them, as Grok Bot
clones only when "the user explicitly asks you to clone or check the repo out locally"
(~/code/atlas-studies/grokbot/skills/managed/code-changes/SKILL.md, line 7); everywhere else a
change to code goes to a coding job."""

import pytest

from atlas.tools.toolsets import CODING_AGENT, tools_in

CHECKOUTS = {"CloneGitHubRepository", "PublishGitHubBranch", "CheckGitHubWrite"}


@pytest.mark.parametrize("toolset", ["chat", "routine"])
def test_a_run_the_user_asks_in_may_check_a_repository_out(toolset: str) -> None:
    offered = set(tools_in(toolset))

    assert offered >= CHECKOUTS
    assert CODING_AGENT in offered


@pytest.mark.parametrize("toolset", ["proactive", "wake_up", "round", "child", "compose"])
def test_work_nobody_asked_for_and_subagents_never_check_a_repository_out(toolset: str) -> None:
    assert CHECKOUTS.isdisjoint(tools_in(toolset))
