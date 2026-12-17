"""The coding agents a coding job goes to and the places it runs, by the values a job, the user's
word on their own coding agents and the wire keep, and what each coding agent is (`KINDS`): what
the user reads it as, whether its model calls go through Atlas's model relay, the command secrets
the user's own is given, and whether it signs in on the cloud computer; and why no model can
serve a job (`NoModel`); and the limits a job runs under wherever it runs. A leaf: it imports
nothing of Atlas."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

type BuiltInAgent = Literal["atlas", "pi", "claude_code", "codex"]
type WireCodingAgent = Literal["atlas", "pi", "claude_code", "codex", "acp"]
type CodingAgentName = str
# The user's own closed-source coding agents gated behind config.yaml until a legal OK.
type UsersAgent = Literal["claude_code", "codex"]
type Place = Literal["cloud_computer", "mac"]
type CodingExecutionMode = Literal["plan", "build", "auto"]
type CodingWorkspaceMode = Literal["worktree", "direct"]

ATLAS: Literal["atlas"] = "atlas"
PI: Literal["pi"] = "pi"
ACP: Literal["acp"] = "acp"
DEFAULT_AGENT: BuiltInAgent = PI
USERS: tuple[UsersAgent, ...] = ("claude_code", "codex")
WIRE_AGENTS: tuple[WireCodingAgent, ...] = ("atlas", "pi", "claude_code", "codex", "acp")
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
MOST_RUNNING = 6
MAX_CONCURRENT_LIMIT = 12

_HARNESS_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_HARNESS_COMMAND = re.compile(r"^[A-Za-z0-9._/@+:-]{1,200}$")
_STATE_DIR_SEGMENT = re.compile(r"^[A-Za-z0-9._-]+$")
_MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}$")
_ACP_PREFIX = "acp:"
MAX_HARNESS_ARGS = 16
MAX_HARNESS_ARG_LEN = 200
MAX_HARNESS_STATE_DIRS = 4
MAX_ACP_HARNESSES = 20

# Top-level dotfolders owned by the OS, shell, cloud CLIs, or Atlas's built-in agents.
_FORBIDDEN_STATE_ROOTS = frozenset(
    {
        ".ssh",
        ".aws",
        ".docker",
        ".kube",
        ".azure",
        ".gnupg",
        ".vercel",
        ".fly",
        ".supabase",
        ".railway",
        ".terraform.d",
        ".wrangler",
        ".claude",
        ".codex",
        ".pi",
        ".git",
        ".netrc",
        "Atlas",
        "Library",
        "coding-jobs",
        "chats",
        "routines",
        "uploads",
        "downloads",
        "earlier",
    }
)
# Shared XDG roots that must never be mounted whole (only dedicated subpaths underneath).
_SHARED_XDG_ROOTS = frozenset({".config", ".local", ".local/share", ".local/state", ".cache"})
_FORBIDDEN_STATE_PREFIXES = (
    ".config/gh",
    ".config/git",
    ".config/glab-cli",
    ".config/gcloud",
    ".config/opencode",
    ".local/share/opencode",
    ".local/share/atlas-claude-code",
    ".local/share/atlas-codex",
    ".local/share/atlas-pi",
    ".local/share/claude",
    ".local/state/claude",
)


@dataclass(frozen=True)
class AcpHarness:
    """One user-configured open-source ACP coding harness."""

    id: str
    name: str
    command: str
    args: tuple[str, ...] = ()
    state_dirs: tuple[str, ...] = ()
    model: str | None = None

    @property
    def agent_id(self) -> str:
        return f"{_ACP_PREFIX}{self.id}"


OPEN_SOURCE_ACP_PRESETS: tuple[AcpHarness, ...] = (
    AcpHarness(
        id="opencode",
        name="OpenCode",
        command="opencode",
        args=("acp",),
        state_dirs=(),
    ),
    AcpHarness(
        id="openhands",
        name="OpenHands",
        command="openhands",
        args=("acp",),
        state_dirs=(".openhands",),
    ),
    AcpHarness(
        id="qwen",
        name="Qwen Code",
        command="qwen",
        args=("--acp",),
        state_dirs=(".qwen",),
    ),
    AcpHarness(
        id="hermes",
        name="Hermes",
        command="hermes",
        args=("acp",),
        state_dirs=(".hermes",),
    ),
    AcpHarness(
        id="kimi",
        name="Kimi CLI",
        command="kimi",
        args=("acp",),
        state_dirs=(".kimi",),
    ),
    AcpHarness(
        id="goose",
        name="Goose",
        command="goose",
        args=("acp",),
        state_dirs=(".config/goose",),
    ),
    AcpHarness(
        id="cline",
        name="Cline",
        command="cline",
        args=("--acp",),
        state_dirs=(".cline",),
    ),
    AcpHarness(
        id="gemini",
        name="Gemini CLI",
        command="gemini",
        args=("--experimental-acp",),
        state_dirs=(".gemini",),
    ),
    AcpHarness(
        id="claude-acp",
        name="Claude Code (ACP)",
        command="npx",
        args=("-y", "@agentclientprotocol/claude-agent-acp"),
        state_dirs=(),
    ),
    AcpHarness(
        id="codex-acp",
        name="Codex (ACP)",
        command="npx",
        args=("-y", "@agentclientprotocol/codex-acp"),
        state_dirs=(),
    ),
    AcpHarness(
        id="amp",
        name="Amp",
        command="amp",
        args=("acp",),
        state_dirs=(".config/amp",),
    ),
)


def acp_slug(agent: str | None) -> str | None:
    """The harness slug when `agent` names an ACP harness (`acp:<slug>`), else None."""
    if not isinstance(agent, str) or not agent.startswith(_ACP_PREFIX):
        return None
    slug = agent[len(_ACP_PREFIX) :]
    return slug if _HARNESS_SLUG.fullmatch(slug) else None


def is_acp_agent(agent: str | None) -> bool:
    return acp_slug(agent) is not None


def wire_agent(agent: str | None) -> WireCodingAgent | None:
    """The wire driver name for `agent`: built-ins pass through, `acp:<slug>` maps to `acp`."""
    if agent == ATLAS:
        return ATLAS
    if agent == PI:
        return PI
    if agent in USERS:
        return agent
    if is_acp_agent(agent):
        return ACP
    return None


def validate_harness_slug(slug: str) -> str | None:
    if not _HARNESS_SLUG.fullmatch(slug):
        return (
            "Harness id must be 1 to 32 lowercase letters, digits or hyphens, starting with"
            " a letter or digit."
        )
    if slug in ("atlas", "pi", "claude_code", "codex", "acp"):
        return f"{slug!r} is reserved for a built-in coding agent."
    return None


def validate_harness_name(name: str) -> str | None:
    cleaned = name.strip()
    if not cleaned or len(cleaned) > 60:
        return "Give the harness a name between 1 and 60 characters."
    if any(ord(ch) < 32 for ch in cleaned):
        return "Harness name can't contain control characters."
    return None


def validate_harness_command(command: str) -> str | None:
    if not _HARNESS_COMMAND.fullmatch(command):
        return (
            "Command must be a plain executable name or path (letters, digits and . _ / @ + : -,"
            " no spaces or shell syntax); pass flags in args."
        )
    if ".." in command.split("/"):
        return "Command path can't contain '..'."
    return None


def validate_harness_args(args: Sequence[str]) -> str | None:
    if len(args) > MAX_HARNESS_ARGS:
        return f"At most {MAX_HARNESS_ARGS} arguments are allowed."
    for arg in args:
        if not arg or len(arg) > MAX_HARNESS_ARG_LEN:
            return f"Each argument must be between 1 and {MAX_HARNESS_ARG_LEN} characters."
        if any(ch in arg for ch in ("\0", "\n", "\r")):
            return "Arguments can't contain newlines or null bytes."
    return None


def validate_state_dir(path: str) -> str | None:
    if not path or len(path) > 120:
        return "Each state folder must be a short relative path under the home folder."
    if path.startswith("/") or path.endswith("/") or "//" in path or "\\" in path:
        return (
            f"State folder {path!r} must be a relative POSIX path with no leading or trailing '/'."
        )
    parts = path.split("/")
    if len(parts) > 4:
        return f"State folder {path!r} is nested too deeply (at most 4 path segments)."
    for segment in parts:
        if segment in (".", "..") or not _STATE_DIR_SEGMENT.fullmatch(segment):
            return f"State folder {path!r} contains an invalid path segment."
        if segment.startswith(".env"):
            return f"State folder {path!r} can't reference .env files or folders."
    if not parts[0].startswith("."):
        return (
            f"State folder {path!r} must be a dotfolder under the home folder"
            " (for example .config/goose)."
        )
    if path in _SHARED_XDG_ROOTS:
        return f"Mount a dedicated subfolder inside {path!r}, not the whole folder."
    if parts[0] in _FORBIDDEN_STATE_ROOTS or any(
        path == prefix or path.startswith(f"{prefix}/") for prefix in _FORBIDDEN_STATE_PREFIXES
    ):
        return f"State folder {path!r} is protected and can't be mounted for a custom harness."
    return None


def validate_acp_harness(harness: AcpHarness) -> str | None:
    if (err := validate_harness_slug(harness.id)) is not None:
        return err
    if (err := validate_harness_name(harness.name)) is not None:
        return err
    if (err := validate_harness_command(harness.command)) is not None:
        return err
    if (err := validate_harness_args(harness.args)) is not None:
        return err
    if len(harness.state_dirs) > MAX_HARNESS_STATE_DIRS:
        return f"At most {MAX_HARNESS_STATE_DIRS} state folders are allowed."
    seen: set[str] = set()
    for folder in harness.state_dirs:
        if (err := validate_state_dir(folder)) is not None:
            return err
        if folder in seen:
            return f"Duplicate state folder {folder!r}."
        seen.add(folder)
    if harness.model is not None and not _MODEL_NAME.fullmatch(harness.model):
        return f"{harness.model!r} isn't a valid model name."
    return None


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


OPEN_SOURCE_SECRETS: tuple[str, ...] = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY",
    "GROQ_API_KEY",
    "MISTRAL_API_KEY",
    "XAI_API_KEY",
    "PI_API_KEY",
    "LLM_API_KEY",
    "DASHSCOPE_API_KEY",
    "MOONSHOT_API_KEY",
    "OPENAI_BASE_URL",
    "ANTHROPIC_BASE_URL",
)

KINDS: dict[BuiltInAgent, Kind] = {
    "atlas": Kind(
        "Atlas's coding agent",
        relayed=True,
        models_said="Atlas's coding agent works on Atlas's own model, which a job can't change.",
    ),
    "pi": Kind(
        "Pi",
        secrets=OPEN_SOURCE_SECRETS,
        models=(),
        models_said=(
            "Pi takes any model id configured for it (for example anthropic/claude-sonnet-4-5"
            " or gpt-5)."
        ),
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
    kind = kind_of(agent)
    if kind is None:
        if not is_acp_agent(agent):
            return f"{agent!r} isn't a coding agent Atlas drives."
        if not _MODEL_NAME.fullmatch(model):
            return f"{model!r} isn't a model name."
        return None
    if kind.models is None:
        return kind.models_said
    if not _MODEL_NAME.fullmatch(model):
        return f"{model!r} isn't a model name."
    if kind.models and model not in kind.models and not model.startswith("claude-"):
        return f"{kind.name} doesn't take {model!r}. {kind.models_said}"
    return None


AGENT_NAMES: dict[str, str] = {agent: kind.name for agent, kind in KINDS.items()}


def kind_of(agent: str | None) -> Kind | None:
    """The built-in `Kind` metadata for `agent`, or None for ACP or unknown agents."""
    if agent in KINDS:
        return KINDS[agent]
    return None


def can_relay(agent: str) -> bool:
    """Whether `agent`'s model calls may go through Atlas's model relay."""
    return agent in (ATLAS, PI) or is_acp_agent(agent)


def requires_relay(agent: str) -> bool:
    """Whether `agent` has no key of its own and can only run through Atlas's model relay."""
    return agent == ATLAS


def is_relayed(agent: str) -> bool:
    """Whether `agent` requires Atlas's model relay."""
    return requires_relay(agent)


def has_provider_api_key(secret_names: Iterable[str]) -> bool:
    """Whether any secret name looks like a model provider API key (`*_API_KEY`)."""
    return any(name.endswith("_API_KEY") for name in secret_names)


def wants_relay(agent: str, secret_names: Iterable[str] = ()) -> bool:
    """Whether a job for `agent` with `secret_names` should receive a model relay token."""
    if requires_relay(agent):
        return True
    return can_relay(agent) and not has_provider_api_key(secret_names)


def coding_agent(agent: str | None) -> CodingAgentName | None:
    """`agent` when it is a built-in coding agent or valid ACP harness id (`acp:<slug>`)."""
    if agent in KINDS:
        return agent
    if isinstance(agent, str) and is_acp_agent(agent):
        return agent
    return None


def users(agent: str | None) -> UsersAgent | None:
    """`agent` when it is one of the user's own coding agents."""
    return next((each for each in USERS if each == agent), None)


def place(named: str | None) -> Place | None:
    """`named` when it is a place a coding job runs."""
    return next((each for each in PLACES if each == named), None)
