"""Ambient decision model settings (`models.yaml` `llm.decision`, overridden by `decision:`)."""

from dataclasses import dataclass
from typing import Literal, cast

from atlas import paths
from atlas.config_file import load, section

DecisionProvider = Literal[
    "auto",
    "typesafe",
    "llm",
    "off",
    "openai",
    "anthropic",
    "perplexity",
    "openrouter",
    "gemini",
    "deepseek",
    "local",
]
DECISION_PROVIDERS = frozenset(
    {
        "auto",
        "typesafe",
        "llm",
        "off",
        "openai",
        "anthropic",
        "perplexity",
        "openrouter",
        "gemini",
        "deepseek",
        "local",
    }
)


@dataclass(frozen=True)
class DecisionModel:
    """Ambient work decision model (`models.yaml` `llm.decision`, overridden by `decision:`)."""

    provider: DecisionProvider = "auto"
    model: str = "jev-latest"
    base_url: str | None = None
    yes_at: float = 0.3
    stop_at: float = 0.7
    within: float = 5.0
    llm_within: float = 20.0

    @property
    def sure(self) -> float:
        """Threshold for lifting a stop marked 'sure' (`ambient_decision.LIFTED_BY`)."""
        return self.stop_at


def decision_model() -> DecisionModel:
    """`models.yaml`'s `llm.decision` merged with profile `config.yaml`'s `decision:`."""
    llm = section(load(paths.models_file()), "llm")
    given = {**section(llm, "decision"), **section(load(paths.config_file()), "decision")}
    d = DecisionModel()
    raw = given.get("provider", d.provider)
    provider = "off" if raw is False else str(raw).strip().lower()
    if provider not in DECISION_PROVIDERS:
        raise ValueError(f"Unknown decision.provider {provider!r}.")
    raw_url = given.get("base_url")
    base_url = str(raw_url).strip() if isinstance(raw_url, str) and raw_url.strip() else None
    return DecisionModel(
        provider=cast(DecisionProvider, provider),
        model=str(given.get("model", d.model)),
        base_url=base_url,
        yes_at=float(given.get("yes_at", d.yes_at)),
        stop_at=float(given.get("stop_at", d.stop_at)),
        within=float(given.get("within", d.within)),
        llm_within=float(given.get("llm_within", d.llm_within)),
    )
