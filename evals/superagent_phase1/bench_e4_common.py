"""Shared helpers, metrics aggregation, and transport factory for Track E4 benchmarks."""

from __future__ import annotations

import statistics
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
RESULTS_DIR = HERE / "results"
NOW_DT = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
NOW = NOW_DT.timestamp()


def clock() -> datetime:
    return NOW_DT


def median_range(values: list[float], digits: int = 2) -> dict[str, float]:
    if not values:
        return {"median": 0.0, "min": 0.0, "max": 0.0}
    return {
        "median": round(float(statistics.median(values)), digits),
        "min": round(float(min(values)), digits),
        "max": round(float(max(values)), digits),
    }


def percentile_95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
    return round(float(ordered[idx]), 2)


def usage_dict(usage: Any) -> dict[str, Any]:
    if usage is None:
        return {
            "input_tokens": 0,
            "cached_tokens": 0,
            "output_tokens": 0,
            "reasoning_tokens": 0,
            "cost_usd": 0.0,
        }
    return {
        "input_tokens": int(usage.input_tokens),
        "cached_tokens": int(usage.cached_tokens),
        "output_tokens": int(usage.output_tokens),
        "reasoning_tokens": int(usage.reasoning_tokens),
        "cost_usd": float(usage.cost_usd),
    }


def make_side_model(model: str = "deepseek-flash") -> Any:
    from atlas import config
    from atlas.harness.openai_transport import OpenAITransport, client_from_config
    from atlas.side_model import SideModel

    client = client_from_config(model)
    if client is None:
        raise RuntimeError(f"API key missing for model {model!r}. Source ~/.atlas/keys.env first.")
    return SideModel(
        OpenAITransport(client, model=model, profile="eval-e4"),
        config.language_model().effort.rolodex,
    )
