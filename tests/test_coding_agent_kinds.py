"""atlas.coding_agent_kinds: the coding agents and places a coding job keeps, which the wire takes
as they are, and each coding agent's facts in one record."""

from atlas.coding_agent_kinds import (
    ATLAS,
    DEFAULT_AGENT,
    PI,
    can_relay,
    has_provider_api_key,
    is_relayed,
    requires_relay,
    wants_relay,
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
