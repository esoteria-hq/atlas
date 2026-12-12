"""Dead-link check before sending: `CHECK_LINKS` stays present in both interactive chat and
background/routine communication style prompts."""

from atlas.harness.chat_sections import ONE_RESULT_STYLE, USER_COMMUNICATION_STYLE
from atlas.harness.prompt_sentences import CHECK_LINKS


def test_dead_link_check_guidance_is_present_in_chat_and_background_prompts() -> None:
    assert "404" in CHECK_LINKS
    assert "403" in CHECK_LINKS
    assert CHECK_LINKS in USER_COMMUNICATION_STYLE
    assert CHECK_LINKS in ONE_RESULT_STYLE
