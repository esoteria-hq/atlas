"""Each kind of run's prompt, built as the API builds it (`run_kinds.prompt_of`): the prompt its
kind reads, and a catalog that lists only what it doesn't send."""

import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.harness.prompt import Surface, Trigger
from atlas.store.db import connect
from atlas.store.run_kind import KINDS, kind_of
from tests.api.cloud_computers import name_cloud_computer
from tests.harness.run_kinds import prompt_of


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


def _catalogued(prompt: str) -> set[str]:
    """Every tool the prompt's <dynamic_tool_catalog> lists as one to look up."""
    block = prompt[prompt.index("<dynamic_tool_catalog>") : prompt.index("</dynamic_tool_catalog>")]
    return {name for listed in re.findall(r'tools="([^"]*)"', block) for name in listed.split(",")}


def test_a_sign_ins_catalog_lists_no_tool_it_already_sends(database: sqlite3.Connection) -> None:
    # A login card's sign-in: its task is stored, then task recovery starts it (`login_cards`), on
    # the cloud computer whose browser it signs in on.
    name_cloud_computer()
    prompt, tools = prompt_of(database, "sign-in", trigger="event", toolset="sign_in")

    assert "ReportSignedIn" in tools and "GetDynamicTools" not in tools
    assert _catalogued(prompt) == set()


def test_a_wake_ups_catalog_lists_what_it_looks_up(database: sqlite3.Connection) -> None:
    prompt, tools = prompt_of(database, "wake", trigger="event", toolset="wake_up")

    listed = _catalogued(prompt)
    assert "GetDynamicTools" in tools and listed and listed <= tools
    assert "AskUserQuestion" not in listed and "PublishResultCard" not in listed


@pytest.mark.parametrize(
    ("trigger", "toolset", "subagent_type"),
    [
        ("job", "routine", "routineRun"),
        ("event", "wake_up", None),
        ("compose", "compose", None),
        ("event", "proactive", None),
        ("round", "round", None),
    ],
)
def test_only_the_users_own_conversation_is_offered_to_save_a_skill(
    database: sqlite3.Connection, trigger: Trigger, toolset: str, subagent_type: str | None
) -> None:
    # Its handler refuses it anywhere else (`skills.users_own_conversation`), so no other run may
    # find it with GetDynamicTools either.
    _, tools = prompt_of(
        database, "run", trigger=trigger, toolset=toolset, subagent_type=subagent_type
    )
    _, chat = prompt_of(database, "chat", trigger="chat", toolset="chat")
    _, discussion = prompt_of(database, "card", trigger="job", toolset="discussion")

    assert "UpdateSkill" not in tools
    assert "UpdateSkill" in chat and "UpdateSkill" in discussion


# Every kind of run, started as the API starts it (trigger, toolset, surface, type), with a line
# only the prompt its kind reads has.
EVERY_KIND: dict[str, tuple[Trigger, str, Surface | None, str | None, str]] = {
    "chat": ("chat", "chat", None, None, "## How a turn works"),
    "compose": ("compose", "compose", None, None, "## Compose\n"),
    "routine_run": ("job", "routine", "routine", "routineRun", "## Routine run"),
    "open_item_check": ("job", "proactive", "routine", "openItemCheck", "## Open item check"),
    "brief": ("event", "brief", None, "brief", "## Brief run"),
    "wake_up": ("event", "wake_up", None, None, "use AskUserQuestion to explain"),
    "connection_assessment": (
        "event",
        "connection_assessment",
        None,
        None,
        "this run can't ask the user",
    ),
    "first_discovery": ("event", "first_discovery", None, None, "# First useful discovery"),
    "atlas_own": ("event", "proactive", None, None, "## Looking into a change"),
    "round": ("round", "round", "coordinator", None, "## Doing rounds"),
    "tidy_up": ("round", "tidy_up", "tidy_up", None, "## The hourly tidy-up"),
    "coordinator": ("job", "coordinator", "coordinator", None, "## Deciding"),
    "rolodex_reading": ("job", "rolodex_reading", "rolodex", None, "## Keeping the Rolodex"),
    "rolodex_check": ("job", "rolodex_check", "rolodex", None, "## Checking a Rolodex reading"),
    "financial": ("job", "financial", "financial", "financial", "# Financial run"),
    "discussion": ("job", "discussion", "chat", None, "# Rules that always hold"),
    "brief_discussion": ("job", "brief_discussion", "chat", None, "# Rules that always hold"),
    "sign_in": ("event", "sign_in", None, None, "## Looking into a change"),
    "executor": ("job", "child", None, "executor", "running as the executor Subagent"),
    "knowledgeWork": ("job", "child", None, "knowledgeWork", "as the knowledgeWork Subagent"),
    "computerUse": ("job", "child", None, "computerUse", "as the computerUse Subagent"),
    "userComputerUse": ("job", "child", None, "userComputerUse", "## The user's computer"),
    "watchVideo": ("job", "child", None, "watchVideo", "as the watchVideo Subagent"),
    "videoReview": ("job", "child", None, "videoReview", "as the videoReview Subagent"),
}


def test_every_kind_is_in_the_table() -> None:
    assert set(EVERY_KIND) == {kind.name for kind in KINDS}


@pytest.mark.parametrize("name", list(EVERY_KIND))
def test_each_kind_reads_its_own_prompt(database: sqlite3.Connection, name: str) -> None:
    trigger, toolset, surface, subagent_type, said = EVERY_KIND[name]

    prompt, tools = prompt_of(
        database,
        name,
        trigger=trigger,
        toolset=toolset,
        surface=surface,
        subagent_type=subagent_type,
    )

    assert kind_of(toolset, subagent_type).name == name
    assert said in prompt
    # Only the user's chat talks through SendToUser, and only its prompt says so.
    speaks = "SendToUser is the only user-visible output" in prompt
    assert speaks == ("SendToUser" in tools) == (name == "chat")


# The runs that may hand repository work to a coding job read the Code changes section
# (coding agents ticket 07); only the user's chat acknowledges it in a message, and a run nobody
# watches starts one only on work someone asked for.
CODING_RUNS = {"chat", "routine_run", "wake_up", "coordinator"}


@pytest.mark.parametrize("name", list(EVERY_KIND))
def test_each_run_that_can_start_a_coding_job_reads_code_changes(
    database: sqlite3.Connection, name: str
) -> None:
    name_cloud_computer()
    trigger, toolset, surface, subagent_type, _ = EVERY_KIND[name]

    prompt, tools = prompt_of(
        database,
        name,
        trigger=trigger,
        toolset=toolset,
        surface=surface,
        subagent_type=subagent_type,
    )

    said = "\n## Code changes\n" in prompt
    assert said == ("CodingAgent" in tools) == (name in CODING_RUNS)
    if not said:
        return
    changes = prompt.split("\n## Code changes\n", 1)[1].split("\n\n", 1)[0]
    assert prompt.index("## When your action needs approval") < prompt.index("## Code changes")
    assert prompt.index("## Code changes") < prompt.index("## Security")
    assert 'CodingAgent action "launch"' in changes and 'Don\'t poll "get".' in changes
    assert "never open its pull request, push its work, or make its repository" in changes
    # Asked "what code projects do I have?", Atlas once searched the Mac with Shell behind a card.
    assert 'come from CodingAgent action "projects", never from searching a Mac' in changes
    # Atlas once briefed a Mac job "Do not commit or push", then told the user it disobeyed.
    assert "The job commits its work and Atlas pushes it when the job ends" in changes
    # Asked to push, Atlas once briefed a Linux job "Push the work branch to origin"; with no
    # sign-in its push failed, and Atlas told the user the remote was broken.
    assert (
        "the job's prompt says nothing of pushing, neither to push nor not to, even when" in changes
    )
    assert "never tells it not to commit" in changes
    assert ("SendToUser" in changes) == (name == "chat")
    assert ("never on a repository or problem nobody asked about" in changes) == (name != "chat")


@pytest.mark.parametrize("name", ["tidy_up", "rolodex_reading", "rolodex_check"])
def test_a_run_that_replies_to_nobody_is_not_told_to_say_a_refusal_in_its_reply(
    database: sqlite3.Connection, name: str
) -> None:
    trigger, toolset, surface, subagent_type, _ = EVERY_KIND[name]

    prompt, _ = prompt_of(
        database,
        name,
        trigger=trigger,
        toolset=toolset,
        surface=surface,
        subagent_type=subagent_type,
    )

    assert "Never fabricate data" in prompt
    assert "When a tool refused or failed" not in prompt
