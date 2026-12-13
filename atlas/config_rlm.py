"""Recursive Language Model (RLM) engine policy, read from `rlm:` in profile `config.yaml` when
the `rlm_engine` token trial is switched on."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from atlas import paths
from atlas.config_file import load, section
from atlas.model_settings import Effort

RLM_TRIAL = "rlm_engine"


class RlmPolicy(BaseModel):
    """Budgets and offload thresholds for the experimental RLM execution mode."""

    model_config = ConfigDict(extra="forbid")

    # Empirical crossover on Atlas's ~46K-token prompt (W2/W3/W4/W6): offloading <40K semantic
    # prompts adds multi-turn root overhead; >48K corpora win on cost, peak context, and speed.
    offload_user_chars: int = Field(default=48_000, ge=256, le=2_000_000)
    offload_tool_chars: int = Field(default=2_500, ge=256, le=500_000)
    stdout_max_chars: int = Field(default=6_000, ge=512, le=100_000)
    cell_timeout_seconds: float = Field(default=20.0, gt=0.5, le=180.0)
    max_depth: int = Field(default=2, ge=0, le=4)
    max_subcalls: int = Field(default=40, ge=1, le=500)
    max_subcall_cost_usd: float = Field(default=1.50, gt=0.01, le=50.0)
    max_concurrency: int = Field(default=8, ge=1, le=32)
    subcall_effort: Effort = "low"
    offload_memory_and_rolodex: bool = True


def rlm_policy() -> RlmPolicy:
    """Validate the profile's `rlm:` settings, falling back to defaults when absent."""
    raw = section(load(paths.config_file()), "rlm")
    if not raw:
        return RlmPolicy()
    cleaned: dict[str, Any] = {str(key): value for key, value in raw.items()}
    return RlmPolicy.model_validate(cleaned)
