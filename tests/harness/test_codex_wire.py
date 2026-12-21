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
