"""atlas.coding_agent_kinds: the coding agents and places a coding job keeps, which the wire takes
as they are, and each coding agent's facts in one record."""

from typing import get_args

from atlas.api.contracts.coding_jobs import CodingJobPlace
from atlas.api.contracts.mac_coding_jobs import MacCodingAgent
from atlas.coding_agent_kinds import (
    ATLAS,
    DEFAULT_AGENT,
    KINDS,
    PI,
    PLACES,
    USERS,
    WIRE_AGENTS,
    can_relay,
    coding_agent,
    has_provider_api_key,
    is_relayed,
    place,
    requires_relay,
    users,
    wants_relay,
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


def test_default_agent_and_relay_capabilities() -> None:
    assert DEFAULT_AGENT == PI
    assert can_relay(ATLAS) is True
    assert can_relay(PI) is True
    assert can_relay("acp:goose") is True
    assert can_relay("claude_code") is False
    assert can_relay("codex") is False
    assert requires_relay(ATLAS) is True
    assert requires_relay(PI) is False
    assert requires_relay("acp:goose") is False
    assert is_relayed(ATLAS) is True
    assert is_relayed(PI) is False
    assert has_provider_api_key(["OPENAI_API_KEY"]) is True
    assert has_provider_api_key(["STRIPE_TEST_KEY"]) is False
    assert wants_relay(ATLAS, ["OPENAI_API_KEY"]) is True
    assert wants_relay(PI, ()) is True
    assert wants_relay(PI, ["STRIPE_TEST_KEY"]) is True
    assert wants_relay(PI, ["ANTHROPIC_API_KEY"]) is False
    assert wants_relay("acp:goose", ()) is True
    assert wants_relay("acp:goose", ["OPENAI_API_KEY"]) is False
    assert wants_relay("claude_code", ()) is False
