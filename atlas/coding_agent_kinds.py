"""The coding agents a coding job goes to and the places it runs, by the values a job, the user's
word on their own coding agents and the wire keep, and what each coding agent is (`KINDS`): what
the user reads it as, whether its model calls go through Atlas's model relay, the command secrets
the user's own is given, and whether it signs in on the cloud computer; and why no model can
serve a job (`NoModel`); and the limits a job runs under wherever it runs. A leaf: it imports
nothing of Atlas."""

from dataclasses import dataclass
from typing import Literal

type CodingAgentName = Literal["atlas", "claude_code", "codex"]
# The user's own coding agents, as against Atlas's.
type UsersAgent = Literal["claude_code", "codex"]
type Place = Literal["cloud_computer", "mac"]

ATLAS: CodingAgentName = "atlas"
USERS: tuple[UsersAgent, ...] = ("claude_code", "codex")
CLOUD_COMPUTER: Place = "cloud_computer"
# A desktop app of the user's: "mac" from when only a Mac's took coding jobs, kept as stored.
MAC: Place = "mac"
PLACES: tuple[Place, ...] = (CLOUD_COMPUTER, MAC)
# The platforms, as the device line names them, whose app with Commands on takes a coding job.
TAKES_CODING_JOBS = frozenset({"macos", "linux"})
# The longest one run of a job works, in seconds, wherever it runs: then its coding agent is
# stopped.
LONGEST_JOB = 24 * 60 * 60
# The jobs one coding agent runs at once on one machine; a run past them waits its turn.
MOST_RUNNING = 2


@dataclass(frozen=True)
class NoModel:
    """Why the model relay can serve none of a coding job's calls now (on the user's subscription
    with no AI key), in the user's words."""

    said: str


@dataclass(frozen=True)
class Kind:
    """What a coding agent is, wherever its job runs."""

    # What the user reads it as.
    name: str
    # Only Atlas's coding agent's model calls go through the relay, so only its jobs get a token.
    relayed: bool = False
    # The only command secrets the user's own is given on the cloud computer: its key, then its base
    # address. Any other, a GitHub token among them, would let it act past the server's push rules.
    secrets: tuple[str, ...] = ()
    # Whether it signs in on the cloud computer (Codex's device sign-in); the user's own that
    # doesn't works there only once its key (`secrets[0]`) is saved.
    signs_in: bool = False
    # The models a job may name for it, only when the user asks for one; None for Atlas's coding
    # agent.
    models: tuple[str, ...] | None = None
    models_said: str = ""


KINDS: dict[CodingAgentName, Kind] = {
    "atlas": Kind(
        "Atlas's coding agent",
        relayed=True,
        models_said="Atlas's coding agent works on Atlas's own model, which a job can't change.",
    ),
    "claude_code": Kind(
        "Claude Code",
        secrets=("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL"),
        models=("opus", "sonnet", "haiku"),
        models_said=(
            "Claude Code takes these by name, each its newest Claude model of that kind, or a"
            " full Claude model id (claude-…) the user names."
        ),
    ),
    "codex": Kind(
        "Codex",
        secrets=("OPENAI_API_KEY", "OPENAI_BASE_URL"),
        signs_in=True,
        models=(),
        models_said="Codex takes any OpenAI model the user's account can use, by its OpenAI name.",
    ),
}


def model_refused(agent: CodingAgentName, model: str) -> str | None:
    """Why `agent` can't take `model`, or None when it can."""
    kind = KINDS[agent]
    if kind.models is None:
        return kind.models_said
    if not model.replace("-", "").replace(".", "").replace("_", "").isalnum() or len(model) > 80:
        return f"{model!r} isn't a model name."
    if kind.models and model not in kind.models and not model.startswith("claude-"):
        return f"{kind.name} doesn't take {model!r}. {kind.models_said}"
    return None


AGENT_NAMES: dict[str, str] = {agent: kind.name for agent, kind in KINDS.items()}


def coding_agent(agent: str | None) -> CodingAgentName | None:
    """`agent` when it is a coding agent Atlas drives."""
    return next((each for each in KINDS if each == agent), None)


def users(agent: str | None) -> UsersAgent | None:
    """`agent` when it is one of the user's own coding agents."""
    return next((each for each in USERS if each == agent), None)


def place(named: str | None) -> Place | None:
    """`named` when it is a place a coding job runs."""
    return next((each for each in PLACES if each == named), None)
