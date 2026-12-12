"""A coding job runs on the cloud computer or on a Mac, and what CodingAgent tells the model holds
for both: reading a transcript, publishing a new project, the files it copies over, the Codex
sign-in and a launch a Mac can't take each say what is true where the job runs, and what only one
place does is said of that place."""

import json
from typing import Any

from atlas.tools.registry import definitions
from tests.api.own_coding_agents import switch_on

type Json = dict[str, Any]


def _coding_agent() -> Json:
    [tool] = [each for each in definitions("chat") if each["name"] == "CodingAgent"]
    return tool


def _action(name: str) -> str:
    """What the model is told an action of CodingAgent does."""
    description = _coding_agent()["description"]
    return description.split(f"\n- {name}: ", 1)[1].split("\n", 1)[0]


def _parameter(name: str) -> str:
    return _coding_agent()["parameters"]["properties"][name]["description"]


def test_dump_says_nothing_of_reading_that_holds_only_on_the_cloud_computer() -> None:
    # SearchFiles never reads a Mac, and a Mac job's transcript is the coding agent's own events,
    # its final report near the end, not on the last line.
    dump = _action("dump")

    assert "SearchFiles" not in dump
    assert "last line" not in dump and "negative offset" not in dump
    assert "where it runs" in dump


def test_a_new_project_on_a_mac_is_told_as_staying_unpublished() -> None:
    stays = "Atlas can't publish a new_repo job's project on a Mac"

    assert stays in _action("launch")
    assert stays in _action("publish_repository")
    assert stays in _parameter("new_repo")


def test_the_chat_asks_only_a_new_projects_name_and_knows_one_on_a_mac_isnt_published() -> None:
    from atlas import paths

    skill = (paths.bundled_skills_dir() / "code-changes" / "SKILL.md").read_text(encoding="utf-8")
    publish = next(line for line in skill.splitlines() if "publish_repository" in line)

    assert "private or public" not in publish
    assert "Atlas can't publish a new_repo job's project on the user's own computer" in publish
    assert "gh repo create --private --source . --push" in publish


def test_a_file_from_the_chat_is_said_to_be_copied_where_the_job_runs() -> None:
    attachments = _coding_agent()["description"].split("Attachments: ", 1)[1].split("\n", 1)[0]

    assert "copies onto the cloud computer" not in attachments
    assert "which the call copies to where the job runs first" in attachments


def test_a_launch_says_nothing_of_offering_the_cloud_computer_a_profile_may_not_have() -> None:
    # Self-hosted, with no cloud computer, jobs run on a Mac: a refused launch's own words say
    # what else the user has.
    assert "offer the cloud computer" not in json.dumps(_coding_agent())


def test_the_codex_sign_in_is_said_to_be_the_cloud_computers_alone() -> None:
    switch_on("codex")

    sign_in = _action("sign_in")

    assert "when a Codex job on the cloud computer failed for want of a sign-in" in sign_in
    assert "Codex on a Mac works under the user's sign-in there, which this doesn't change" in (
        sign_in
    )
