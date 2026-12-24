"""The language model settings models.yaml's `llm:` holds, and their checks: the model, the
reasoning effort per kind of call, the summaries a run's calls stream, and the compression
threshold. `atlas.config.language_model` reads them."""

from dataclasses import dataclass
from typing import Any, Literal, cast, get_args

type Effort = Literal["none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"]
_EFFORTS: tuple[str, ...] = get_args(Effort.__value__)
# The reasoning summaries a run's calls ask OpenAI for (its `reasoning.summary`); "none" asks for
# none, as an organization OpenAI hasn't verified must.
type ReasoningSummary = Literal["auto", "concise", "detailed", "none"]
_REASONING_SUMMARIES: tuple[str, ...] = get_args(ReasoningSummary.__value__)


@dataclass(frozen=True)
class Efforts:
    """The reasoning effort sent with each kind of model call."""

    run: Effort
    compression_summary: Effort
    # The hourly memory upkeep, and learning the user's voice.
    memory_upkeep: Effort
    title: Effort
    # Side calls outside a run: offer replies, page suggestions, write-up parts.
    rolodex: Effort
    vision: Effort
    # Short readings of the user's words: a routine sentence, a Compose app act, a draft revision.
    reading: Effort = "low"
    # Background runs (rounds, routines, wake-ups, tidy-up, card valuation, Rolodex readings).
    background_run: Effort = "medium"
    # Non-clone worker subagents.
    subagent_run: Effort = "medium"
    # Compose over the user's screen or Atlas window.
    compose: Effort = "low"
    # Live chat status lines written by the side model.
    status_line: Effort = "none"


@dataclass(frozen=True)
class LanguageModelConfig:
    """The one model every call uses, its reasoning effort per task, and the request size, in
    input tokens, at which a session is compressed first."""

    model: str
    effort: Efforts
    compress_at_tokens: int
    # The summaries of its reasoning a run's model calls stream: the step line's thoughts.
    reasoning_summary: ReasoningSummary = "none"


@dataclass(frozen=True)
class ReviewerModel:
    """The model Auto Review runs on, the reasoning effort it checks at, and whether a BLOCK gets
    a second-look verification pass before raising an approval card."""

    model: str
    effort: Effort
    second_look: bool = False


def reasoning_summary(value: object) -> ReasoningSummary:
    if value not in _REASONING_SUMMARIES:
        raise ValueError(
            f"models.yaml llm.reasoning_summary is {value!r}, not one of {_REASONING_SUMMARIES}"
        )
    return cast(ReasoningSummary, value)


def effort(section: dict[str, Any], task: str) -> Effort:
    value = section.get(task)
    if value not in _EFFORTS:
        raise ValueError(f"models.yaml llm.effort.{task} is {value!r}, not one of {_EFFORTS}")
    return cast(Effort, value)


def efforts_from(defaults: dict[str, Any], model: str | None) -> Efforts:
    """Resolve `llm.effort` defaults with any per-model overrides under `models:`."""
    raw_models = defaults.get("models")
    models = cast(dict[str, Any], raw_models) if isinstance(raw_models, dict) else {}
    raw_override = models.get(model) if model is not None else None
    override = cast(dict[str, Any], raw_override) if isinstance(raw_override, dict) else {}
    merged: dict[str, Any] = {
        "reading": "low",
        "background_run": "medium",
        "subagent_run": "medium",
        "compose": "low",
        "status_line": "none",
        **defaults,
        **override,
    }
    return Efforts(
        run=effort(merged, "run"),
        compression_summary=effort(merged, "compression_summary"),
        memory_upkeep=effort(merged, "memory_upkeep"),
        title=effort(merged, "title"),
        rolodex=effort(merged, "rolodex"),
        vision=effort(merged, "vision"),
        reading=effort(merged, "reading"),
        background_run=effort(merged, "background_run"),
        subagent_run=effort(merged, "subagent_run"),
        compose=effort(merged, "compose"),
        status_line=effort(merged, "status_line"),
    )
