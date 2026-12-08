"""atlas.coding_agent_kinds: the coding agents and places a coding job keeps, which the wire takes
as they are, and each coding agent's facts in one record."""

from typing import get_args

from atlas.api.contracts.coding_jobs import CodingJobPlace
from atlas.api.contracts.mac_coding_jobs import MacCodingAgent
from atlas.coding_agent_kinds import (
    KINDS,
    PI,
    PLACES,
    USERS,
    WIRE_AGENTS,
    coding_agent,
    place,
    users,
    wire_agent,
)


def test_the_wire_takes_every_coding_agent_and_place_a_job_keeps() -> None:
    assert get_args(MacCodingAgent.__value__) == WIRE_AGENTS
    assert set(KINDS) < set(WIRE_AGENTS)
    assert get_args(CodingJobPlace.__value__) == PLACES


def test_only_atlas_coding_agent_is_relayed_and_non_atlas_agents_have_secrets() -> None:
    assert [agent for agent, kind in KINDS.items() if kind.relayed] == ["atlas"]
    assert tuple(agent for agent, kind in KINDS.items() if not kind.relayed) == (PI, *USERS)
    assert all(KINDS[agent].secrets for agent in (PI, *USERS))
    assert not KINDS["atlas"].secrets


def test_a_name_outside_the_lists_is_none() -> None:
    assert coding_agent("opencode") is None
    assert users("atlas") is None
    assert users("pi") is None
    assert place("windows") is None
    assert (
        coding_agent("codex"),
        coding_agent("pi"),
        coding_agent("acp:goose"),
        wire_agent("acp:goose"),
        users("claude_code"),
        place("mac"),
    ) == (
        "codex",
        "pi",
        "acp:goose",
        "acp",
        "claude_code",
        "mac",
    )
