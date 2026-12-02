"""The user's own Claude Code and Codex stay off in Atlas until the developer has a legal OK for
each (docs/adr/2026-11-13-the-users-own-coding-agents-are-off-until-a-legal-ok.md); config.yaml's
`coding_agents:` switches each on, on the cloud computer and the Mac alike. While one is off,
CodingAgent and the chat's Code changes never offer it, a launch, a follow-up, a sign-in or a
default naming it is refused in words the model can tell the user, and its jobs still read."""

import json
from typing import Any

import pytest

from atlas.store import coding_agent_choices
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_system_prompt, frozen_tool_catalog
from atlas.tools.registry import kind_tools
from tests.api.own_coding_agents import switch_off, switch_on
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_coding_jobs import LAUNCH, coding_agent, output
from tests.api.test_ws_coding_jobs import named as named
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.harness.run_kinds import kind
from tests.harness.test_chat_v2_prompt import chat

type Json = dict[str, Any]

OFF = {
    "claude_code": (
        "The user's own Claude Code isn't available in Atlas yet. Tell the user so in words, and"
        " that Atlas's coding agent can do the job: launch with agent atlas when they want it."
    ),
    "codex": (
        "The user's own Codex isn't available in Atlas yet. Tell the user so in words, and that"
        " Atlas's coding agent can do the job: launch with agent atlas when they want it."
    ),
}


def _offered() -> Json:
    """CodingAgent as a chat is offered it now."""
    tools, catalog = kind_tools(kind("chat"))
    [tool] = [each for each in [*tools, *catalog] if each["name"] == "CodingAgent"]
    return tool


def _agent(tool: Json) -> str:
    return tool["parameters"]["properties"]["agent"]["description"]


def _actions(tool: Json) -> list[str]:
    return tool["parameters"]["properties"]["action"]["enum"]


def _code_changes() -> str:
    return chat(cloud_computer=True).split("\n## Code changes\n", 1)[1].split("\n\n", 1)[0]


def _starts(fake_cloud_computer: FakeCloudComputer) -> list[Json]:
    return [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]


def _call(fake_openai: FakeOpenAI, rpc: Rpc, session: str, arguments: Json, call_id: str) -> Json:
    """The chat's next turn makes one CodingAgent call; what it answered."""
    fake_openai.reply(coding_agent(arguments, call_id))
    fake_openai.reply("Done.")
    rpc.submit(session, "Go on.")
    return output(fake_openai, call_id)


def test_with_the_defaults_only_atlass_coding_agent_is_offered() -> None:
    tool = _offered()

    said = json.dumps(tool)
    for own in ("claude_code", "codex", "Claude Code", "Codex", "Pro or Max", "OPENAI_API_KEY"):
        assert own not in said, own
    assert _agent(tool) == "Which coding agent does the job: atlas (Atlas's coding agent)."
    for only_their_own in ("choose", "sign_in", "models"):
        assert only_their_own not in _actions(tool), only_their_own
    assert "model" not in tool["parameters"]["properties"]
    changes = _code_changes()
    assert "launch with that agent" not in changes and '"choose"' not in changes
    assert "The user's own Claude Code and Codex aren't available in Atlas yet" in changes
    assert "never write the change yourself instead" in changes


def test_switched_on_the_users_claude_code_alone_is_offered_beside_atlass() -> None:
    switch_on("claude_code")

    tool = _offered()

    assert "atlas (Atlas's coding agent), or the user's own claude_code, only" in _agent(tool)
    assert {"choose", "models"} <= set(_actions(tool)) and "sign_in" not in _actions(tool)
    said = json.dumps(tool)
    assert "Claude Code" in said and "Codex" not in said and "OPENAI_API_KEY" not in said
    changes = _code_changes()
    assert "when the user names their own Claude Code, launch with that agent" in changes
    assert "The user's own Codex isn't available in Atlas yet" in changes


def test_switched_on_both_are_offered_as_before() -> None:
    switch_on()

    tool = _offered()

    assert "or the user's own claude_code or codex, only" in _agent(tool)
    assert {"choose", "models", "sign_in"} <= set(_actions(tool))
    changes = _code_changes()
    assert "when the user names their own Claude Code or Codex, launch with that agent" in changes
    assert "available in Atlas yet" not in changes


def test_a_chat_made_before_a_switch_is_offered_what_it_says_at_its_next_turn(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Hello.")
    rpc.submit(session, "Hi.")

    def pinned() -> str:
        with connect() as database:
            [tool] = [
                each
                for each in frozen_tool_catalog(database, session)
                if each["name"] == "CodingAgent"
            ]
            return json.dumps(tool) + (frozen_system_prompt(database, session) or "")

    assert "launch with that agent" not in pinned() and "claude_code" not in pinned()
    switch_on("claude_code")
    fake_openai.reply("Hello again.")
    rpc.submit(session, "Still there?")
    assert "launch with that agent" in pinned() and "claude_code" in pinned()

    switch_off()
    fake_openai.reply("Yes.")
    rpc.submit(session, "And now?")
    assert "launch with that agent" not in pinned() and "claude_code" not in pinned()


@pytest.mark.parametrize("agent", ["claude_code", "codex"])
@pytest.mark.parametrize("where", ["cloud_computer", "mac"])
def test_a_launch_naming_an_agent_switched_off_is_refused_and_starts_nothing(
    agent: str,
    where: str,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    session = rpc.call("session.create")["session_id"]

    told = _call(fake_openai, rpc, session, {**LAUNCH, "agent": agent, "where": where}, "launch")

    assert told["error"] == OFF[agent]
    assert _starts(fake_cloud_computer) == []
    with connect() as database:
        assert coding_agent_choices.read(database).place(agent) is None


def test_choose_and_models_refuse_an_agent_switched_off_and_its_sign_in_is_not_offered(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    switch_on("claude_code")
    session = rpc.call("session.create")["session_id"]

    chose = _call(
        fake_openai, rpc, session, {"action": "choose", "agent": "codex", "default": True}, "c"
    )
    models = _call(fake_openai, rpc, session, {"action": "models", "agent": "codex"}, "m")
    signed = _call(fake_openai, rpc, session, {"action": "sign_in", "agent": "codex"}, "s")

    assert (chose["error"], models["error"]) == (OFF["codex"], OFF["codex"])
    assert "'sign_in' is not one of" in signed["error"]
    with connect() as database:
        assert coding_agent_choices.read(database).default == "atlas"
    assert not [r for r in fake_cloud_computer.requests if "codex" in json.dumps(r.body)]


def test_a_default_kept_while_its_agent_was_on_goes_to_atlass_coding_agent_once_it_is_off(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    with connect() as database:
        coding_agent_choices.make_default(database, "codex", now=1.0)
    session = rpc.call("session.create")["session_id"]

    started = _call(fake_openai, rpc, session, LAUNCH, "launch")

    assert started["agent"] == "Atlas's coding agent"
    [start] = _starts(fake_cloud_computer)
    assert start.get("agent", "atlas") == "atlas" and "model_relay" in start


def test_a_job_whose_agent_is_switched_off_since_still_reads_but_takes_no_more_work(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    switch_on("codex")
    session = rpc.call("session.create")["session_id"]
    launched = _call(
        fake_openai, rpc, session, {**LAUNCH, "agent": "codex", "where": "cloud_computer"}, "l"
    )
    job_id = launched["job_id"]
    switch_off()

    more = _call(
        fake_openai,
        rpc,
        session,
        {"action": "reply", "job_id": job_id, "prompt": "And a test."},
        "r",
    )
    got = _call(fake_openai, rpc, session, {"action": "get", "job_id": job_id}, "g")
    listed = _call(fake_openai, rpc, session, {"action": "list"}, "ls")

    assert more["error"] == (
        "This job's coding agent, the user's own Codex, isn't available in Atlas yet, so it takes"
        " no more work; get, list and dump still read the job. Tell the user so in words, and"
        " that Atlas's coding agent can do the job: launch with agent atlas when they want it."
    )
    assert not [r for r in fake_cloud_computer.requests if r.path == "/coding/reply"]
    assert (got["job_id"], got["agent"]) == (job_id, "Codex")
    assert [job["job_id"] for job in listed["jobs"]] == [job_id]
