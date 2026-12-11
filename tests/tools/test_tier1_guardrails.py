"""Tier 1 prompt and tool guardrails: dead-link verification and signed-out unverified reminder."""

from atlas.connections.reach import UNVERIFIED_AFTER_SIGN_OUT
from atlas.harness.chat_sections import ONE_RESULT_STYLE, USER_COMMUNICATION_STYLE


def test_chat_style_prompts_verify_links_and_drop_404s() -> None:
    for prompt in (USER_COMMUNICATION_STYLE, ONE_RESULT_STYLE):
        assert "404" in prompt
        assert "WebFetch" in prompt
        assert "403" in prompt


def test_unverified_after_sign_out_wording() -> None:
    assert "read nothing" in UNVERIFIED_AFTER_SIGN_OUT
    assert "mark it unverified" in UNVERIFIED_AFTER_SIGN_OUT
