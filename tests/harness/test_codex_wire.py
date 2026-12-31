"""Unit tests for Codex wire usage accounting."""

from atlas.harness.codex_wire import usage_of


def test_usage_of_splits_cached_from_total_input_and_records_reasoning() -> None:
    usage = usage_of(
        {
            "inputTokens": 34_144,
            "cachedInputTokens": 33_946,
            "cacheWriteInputTokens": 0,
            "outputTokens": 420,
            "reasoningOutputTokens": 280,
        }
    )

    assert usage.input_tokens == 198
    assert usage.cached_tokens == 33_946
    assert usage.cache_write_tokens == 0
    assert usage.output_tokens == 420
    assert usage.reasoning_tokens == 280
    assert usage.input_tokens + usage.cached_tokens + usage.cache_write_tokens == 34_144


def test_usage_of_clamps_uncached_input_at_zero() -> None:
    usage = usage_of(
        {
            "inputTokens": 100,
            "cachedInputTokens": 120,
            "outputTokens": 10,
        }
    )

    assert usage.input_tokens == 0
    assert usage.cached_tokens == 120
    assert usage.reasoning_tokens == 0


def test_strip_codex_pua_citation_markers_from_text_and_tool_arguments() -> None:
    from atlas.harness.codex_wire import join_text, tool_arguments
    from atlas.harness.model_markup import json_cleaned, text_without_dsml

    leaked = (
        "Mountain View has rain through Friday "
        "\ue200cite\ue202turn0search0\ue202turn0search2\ue201. "
        "Sunset reaches 5:30 pm on Jan 30\ue200cite\ue202turn0search1\ue201 and 6:00 pm on Feb 27."
    )
    expected = (
        "Mountain View has rain through Friday. "
        "Sunset reaches 5:30 pm on Jan 30 and 6:00 pm on Feb 27."
    )

    assert text_without_dsml(leaked) == expected
    assert join_text("", leaked) == expected

    args_json = tool_arguments({"content": leaked, "end_turn": True})
    assert "\ue200" not in args_json
    assert "\ue201" not in args_json
    assert expected in args_json

    escaped_json = (
        '{"content": "Rainy week \\ue200cite\\ue202turn0search0\\ue201.", "end_turn": true}'
    )
    cleaned_escaped = json_cleaned(escaped_json)
    assert "turn0search0" not in cleaned_escaped
    assert "Rainy week." in cleaned_escaped

    plain_multiline = "  indented line\nsecond line  "
    assert text_without_dsml(plain_multiline) == plain_multiline
