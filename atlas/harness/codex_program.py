"""How Atlas starts the user's own Codex for a chat on their ChatGPT subscription
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md)."""

import json
import logging
import os
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from atlas import config, paths
from atlas.config import Effort
from atlas.harness import codex_app_server, model_lists
from atlas.harness.codex_app_server import CodexBroke, Connection
from atlas.store.model_keys import SignInFolder
from atlas.store.sessions import JsonObject

logger = logging.getLogger(__name__)

KNOWN_GOOD = "0.172.0"
# An app-server accepts these as `--disable <feature>`.
SWITCHED_OFF = (
    "shell_tool",
    "unified_exec",
    "code_mode_host",
    "multi_agent",
    "multi_agent_v2",
    "apps",
    "plugins",
    "image_generation",
    "view_image",
    "sleep_tool",
    "browser_use",
    "computer_use",
    "goals",
    "skill_search",
    "tool_suggest",
    "in_app_browser",
    "shell_snapshot",
    "hooks",
    "memories",
)
_SETTINGS = {
    "web_search": '"disabled"',
    "skills.include_instructions": "false",
    "skills.bundled.enabled": "false",
    "include_environment_context": "false",
    "include_environment_context_time": "false",
    "include_permissions_instructions": "false",
    "include_apps_instructions": "false",
    "include_collaboration_mode_instructions": "false",
    "notify": "[]",
    "developer_instructions": '""',
    "personality": '"none"',
    "model_reasoning_effort": '"low"',
    "memories.use_memories": "false",
    "memories.generate_memories": "false",
    "check_for_update_on_startup": "false",
}
_USER_EXTENSION_SECTIONS = ("mcp_servers", "plugins", "apps")
MODEL = "gpt-6.2-sol"
# Codex's own entry for this model offers tools only through code mode, which Atlas never runs.
MODEL_ENTRY: JsonObject = {
    "display_name": "GPT-6.2-Sol",
    "description": "Fast, go-to model for coding and everyday work.",
    "default_reasoning_level": "low",
    "supported_reasoning_levels": [
        {"effort": "low", "description": "Fast responses with lighter reasoning"},
        {"effort": "medium", "description": "Balances speed and reasoning depth"},
        {"effort": "high", "description": "Greater reasoning depth for complex problems"},
        {"effort": "xhigh", "description": "Extra high reasoning depth for complex problems"},
        {"effort": "max", "description": "Maximum reasoning depth for the hardest problems"},
        {"effort": "ultra", "description": "Maximum reasoning with automatic task delegation"},
    ],
    "shell_type": "disabled",
    "visibility": "list",
    "supported_in_api": True,
    "priority": 1,
    "additional_speed_tiers": [],
    "service_tiers": [],
    "available_access_programs": {
        "cyber": ["standard"],
        "daybreak_availability": "unavailable_for_model",
    },
    "availability_nux": None,
    "upgrade": None,
    "include_skills_usage_instructions": False,
    "include_plugin_usage_instructions": False,
    "include_apps_usage_instructions": False,
    "default_reasoning_summary": "none",
    "support_verbosity": True,
    "default_verbosity": "low",
    "apply_patch_tool_type": None,
    "web_search_tool_type": "text",
    "truncation_policy": {"mode": "tokens", "limit": 10000},
    "supports_image_detail_original": True,
    "context_window": 500000,
    "max_context_window": 872000,
    "comp_hash": "3000",
    "effective_context_window_percent": 95,
    "experimental_supported_tools": [],
    "input_modalities": ["text", "image"],
    "supports_search_tool": False,
    "supports_experimental_context": False,
    "use_responses_lite": False,
    "supports_parallel_tool_calls": True,
    "supports_reasoning_effort_updates": True,
    "node_repl_auto_review_required": True,
    "node_repl_disabled": True,
    "base_instructions": "Atlas gives its instructions with each thread.",
}

# Never an OpenAI key: it would bill the turn to an API account instead of the plan.
_CODEX_SEES = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "SHELL",
        "TMPDIR",
        "TERM",
        "LANG",
        "CODEX_HOME",
        "HTTPS_PROXY",
        "https_proxy",
        "HTTP_PROXY",
        "http_proxy",
        "ALL_PROXY",
        "all_proxy",
        "NO_PROXY",
        "no_proxy",
        "NODE_EXTRA_CA_CERTS",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "CODEX_CA_CERTIFICATE",
    }
)
_CODEX_SEES_ALL_OF = ("LC_", "XDG_")

CODEX_MAY = frozenset(
    {"userMessage", "agentMessage", "reasoning", "plan", "contextCompaction", "dynamicToolCall"}
)
CODEX_SEARCH_MAY = CODEX_MAY | frozenset({"webSearch"})
CODEX_PICTURE_MAY = CODEX_MAY | frozenset({"imageGeneration"})
DECLINE: dict[str, JsonObject] = {
    "item/commandExecution/requestApproval": {"decision": "decline"},
    "item/fileChange/requestApproval": {"decision": "decline"},
    "execCommandApproval": {"decision": "denied"},
    "applyPatchApproval": {"decision": "denied"},
    "mcpServer/elicitation/request": {"action": "decline"},
}
DECLINED = "Atlas doesn't allow that here: only Atlas's tools work."

type Account = Literal["chatgpt", "api-key", "signed-out"]


@dataclass(frozen=True)
class Opened:
    """A Codex started and asked who it is signed in as."""

    connection: Connection
    work: Path
    account: Account
    plan: str | None
    email: str | None
    version: str | None
    models: tuple[model_lists.ModelChoice, ...] = ()


def environment(sign_in: SignInFolder = "program") -> dict[str, str]:
    """The environment the user's Codex starts with: `_CODEX_SEES` of the engine's, and on a PC
    Windows's own folders, nothing else; for Atlas's own sign-in, its folder as Codex's own
    (`paths.plan_sign_in_dir`), which only the app's sign-in makes."""
    sees = _CODEX_SEES.union(paths.windows_own())
    own = {
        name: value
        for name, value in os.environ.items()
        if name in sees or name.startswith(_CODEX_SEES_ALL_OF)
    }
    if sign_in == "atlas":
        own["CODEX_HOME"] = str(paths.plan_sign_in_dir("chatgpt"))
    return own


# ChatGPT's plans as OpenAI sells them, by Codex's `planType`.
_PLANS = {
    "free": "ChatGPT Free",
    "go": "ChatGPT Go",
    "plus": "ChatGPT Plus",
    "pro": "ChatGPT Pro",
    "team": "ChatGPT Business",
    "business": "ChatGPT Business",
    "enterprise": "ChatGPT Enterprise",
    "edu": "ChatGPT Edu",
}


def plan_words(plan: str | None) -> str | None:
    """The ChatGPT plan Codex names, as OpenAI sells it ("ChatGPT Plus"); None for one Atlas
    doesn't know."""
    return _PLANS.get(plan) if plan else None


def model(override: str | None = None) -> str:
    """The model a chat on the ChatGPT subscription runs on: the chosen Settings override, else
    config.yaml's `chatgpt_model:`, else the one Atlas was proven with."""
    if isinstance(override, str) and override.strip():
        return override.strip()
    named = config.setting("chatgpt_model")
    return str(named).strip() if isinstance(named, str) and named.strip() else MODEL


type CodexEffort = Literal["low", "medium", "high", "xhigh", "max", "ultra"]
_CODEX_EFFORT_ORDER: tuple[CodexEffort, ...] = ("low", "medium", "high", "xhigh", "max", "ultra")


def reasoning_effort(effort: Effort | None) -> CodexEffort:
    """Map Atlas's Effort into Codex's native reasoning effort levels without remapping."""
    if effort in (None, "none", "minimal", "low"):
        return "low"
    if effort == "medium":
        return "medium"
    if effort == "xhigh":
        return "xhigh"
    if effort == "max":
        return "max"
    if effort == "ultra":
        return "ultra"
    return "high"


def _effective_effort(
    effort: Effort | None,
    chosen_model: str | None = None,
    *,
    sign_in: SignInFolder = "program",
) -> CodexEffort:
    """Keep the user's chosen level verbatim when the model supports it (or when uncached);
    clamp to the highest supported level only if the model's cached catalog explicitly excludes
    it."""
    wanted = reasoning_effort(effort)
    cached = _cached_catalog_entry(model(chosen_model), sign_in)
    if cached is None:
        return wanted
    supported = model_lists.map_efforts(cached.get("supported_reasoning_levels"))
    if not supported or wanted in supported:
        return wanted
    wanted_rank = _CODEX_EFFORT_ORDER.index(wanted)
    lower = [level for level in supported if _CODEX_EFFORT_ORDER.index(level) <= wanted_rank]
    return cast(CodexEffort, lower[-1] if lower else supported[0])


def arguments(
    codex: Path,
    models: Path | None,
    chosen_model: str | None = None,
    effort: Effort | None = None,
    *,
    sign_in: SignInFolder = "program",
) -> list[str]:
    """`codex app-server` with Codex's own tools off, reading the model entry at `models` when
    provided."""
    argv = [str(codex), "app-server"]
    for feature in SWITCHED_OFF:
        argv += ["--disable", feature]
    settings = {
        **_SETTINGS,
        "model": json.dumps(model(chosen_model)),
        "model_reasoning_effort": json.dumps(
            _effective_effort(effort, chosen_model, sign_in=sign_in)
        ),
    }
    if models is not None:
        settings["model_catalog_json"] = json.dumps(str(models))
    for name, value in settings.items():
        argv += ["-c", f"{name}={value}"]
    return argv


def with_web_search(argv: list[str]) -> list[str]:
    """Enable Codex's native live web search on `argv` while keeping every local tool off."""
    return ['web_search="live"' if item == 'web_search="disabled"' else item for item in argv]


# Model-capability fields copied from Codex's own `models_cache.json` onto Atlas's isolated
# `MODEL_ENTRY` so new models keep their real context window, reasoning levels, and display name
# without ever pulling Codex's `tool_mode`, `model_messages`, or built-in tool flags into Atlas.
_SAFE_CATALOG_FIELDS = (
    "display_name",
    "description",
    "supported_reasoning_levels",
    "context_window",
    "max_context_window",
    "effective_context_window_percent",
    "comp_hash",
    "input_modalities",
    "support_verbosity",
    "default_verbosity",
    "supports_image_detail_original",
    "supports_reasoning_effort_updates",
    "truncation_policy",
)


def codex_home(sign_in: SignInFolder) -> Path:
    if sign_in == "atlas":
        return paths.plan_sign_in_dir("chatgpt")
    env_home = os.environ.get("CODEX_HOME", "").strip()
    return Path(env_home).expanduser() if env_home else Path.home() / ".codex"


def _models_cache_entries(sign_in: SignInFolder) -> list[JsonObject]:
    cache_path = codex_home(sign_in) / "models_cache.json"
    try:
        raw: object = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = cast(dict[str, object], raw).get("models") if isinstance(raw, dict) else None
    if not isinstance(entries, list):
        return []
    return [
        cast(JsonObject, item) for item in cast(list[object], entries) if isinstance(item, dict)
    ]


def _cached_catalog_entry(slug: str, sign_in: SignInFolder = "program") -> JsonObject | None:
    """Codex's own cached catalog entry for `slug` when present in `models_cache.json`."""
    for entry in _models_cache_entries(sign_in):
        if entry.get("slug") == slug:
            return dict(entry)
    return None


def cached_models(sign_in: SignInFolder = "program") -> tuple[model_lists.ModelChoice, ...]:
    """Visible models cached in Codex's `models_cache.json`, ordered by priority."""
    visible = [
        entry
        for entry in _models_cache_entries(sign_in)
        if isinstance(entry.get("slug"), str)
        and entry["slug"]
        and entry.get("visibility") == "list"
    ]
    visible.sort(
        key=lambda item: item["priority"] if isinstance(item.get("priority"), int) else 10_000
    )
    choices: list[model_lists.ModelChoice] = []
    for index, entry in enumerate(visible):
        slug = str(entry["slug"])
        display = entry.get("display_name")
        shown = display.strip() if isinstance(display, str) and display.strip() else None
        efforts = model_lists.map_efforts(entry.get("supported_reasoning_levels"))
        choices.append(model_lists.ModelChoice(slug, shown, index == 0, efforts))
    return tuple(choices)


def _parse_model_list(response: object) -> tuple[model_lists.ModelChoice, ...]:
    """Parse Codex app-server's `model/list` answer into visible ModelChoice entries."""
    items = cast(dict[str, object], response).get("data") if isinstance(response, dict) else None
    if not isinstance(items, list):
        return ()
    choices: list[model_lists.ModelChoice] = []
    seen: set[str] = set()
    for raw in cast(list[object], items):
        if not isinstance(raw, dict):
            continue
        entry = cast(dict[str, object], raw)
        if entry.get("hidden") is True:
            continue
        slug = entry.get("id") or entry.get("model")
        if not isinstance(slug, str) or not slug.strip() or slug in seen:
            continue
        seen.add(slug)
        display = entry.get("displayName")
        shown = display.strip() if isinstance(display, str) and display.strip() else None
        efforts = model_lists.map_efforts(entry.get("supportedReasoningEfforts"))
        choices.append(model_lists.ModelChoice(slug, shown, bool(entry.get("isDefault")), efforts))
    return tuple(choices)


def _search_arguments(
    codex: Path,
    models: Path,
    chosen_model: str | None = None,
    *,
    sign_in: SignInFolder = "program",
) -> list[str]:
    """`codex app-server` with every local tool off and only Codex's live web search enabled."""
    return with_web_search(arguments(codex, models, chosen_model, "low", sign_in=sign_in))


def _picture_arguments(
    codex: Path,
    models: Path,
    chosen_model: str | None = None,
    *,
    sign_in: SignInFolder = "program",
) -> list[str]:
    """`codex app-server` with every tool of its own off but the one that makes pictures."""
    argv = arguments(codex, models, chosen_model, "low", sign_in=sign_in)
    at = argv.index("image_generation")
    return [*argv[: at - 1], *argv[at + 1 :]]


def write_models(
    folder: Path,
    chosen_model: str | None = None,
    effort: Effort | None = None,
    *,
    sign_in: SignInFolder = "program",
    but: JsonObject | None = None,
) -> Path:
    """The model entry Codex reads, written in `folder`: starts from Atlas's isolated `MODEL_ENTRY`
    and overlays only safe capability metadata from Codex's `models_cache.json` when present, then
    `but`."""
    models = folder / "models.json"
    slug = model(chosen_model)
    cached = _cached_catalog_entry(slug, sign_in) or {}
    metadata: JsonObject = {key: cached[key] for key in _SAFE_CATALOG_FIELDS if key in cached}
    entry: JsonObject = {
        **MODEL_ENTRY,
        **metadata,
        "slug": slug,
        "default_reasoning_level": _effective_effort(effort, chosen_model, sign_in=sign_in),
    }
    entry.update(but or {})
    models.write_text(json.dumps({"models": [entry]}), encoding="utf-8")
    return models


def version_note(version: str | None) -> str | None:
    """What the user reads when their Codex isn't the one Atlas was proven with; None when it
    is."""
    if version is None or version == KNOWN_GOOD:
        return None
    return (
        f"Atlas was checked with Codex {KNOWN_GOOD}; this computer has {version}. Chats should"
        " still work. If one goes wrong, switch back to a key and report it with Help › Save a"
        " debug report…"
    )


def disabled_extensions(config_read: JsonObject) -> JsonObject:
    """Per-thread config overrides switching off every user-configured MCP server, plugin and app
    in Codex's effective config: Codex deep-merges TOML tables across layers, so `-c
    mcp_servers={}` leaves `[mcp_servers.*]` entries from `~/.codex/config.toml` (such as
    ChatGPT.app's `node_repl`) enabled."""
    effective = config_read.get("config")
    if not isinstance(effective, dict):
        return {}
    disabled: JsonObject = {}
    for section in _USER_EXTENSION_SECTIONS:
        entries = cast(JsonObject, effective).get(section)
        if isinstance(entries, dict) and entries:
            names = cast(JsonObject, entries)
            disabled[section] = {str(name): {"enabled": False} for name in names}
    return disabled


def own_tool_label(item: JsonObject) -> str:
    """Short identifier of a Codex-owned item for logs (kind, plus server/tool when present; never
    arguments or user data)."""
    kind = str(item.get("type") or "")
    server = item.get("server")
    tool = item.get("tool")
    if isinstance(server, str) and server and isinstance(tool, str) and tool:
        return f"{kind} ({server}.{tool})"
    if isinstance(tool, str) and tool:
        return f"{kind} ({tool})"
    return kind


async def decline(codex: Opened, message: JsonObject) -> None:
    """Refuse what `codex` asks of Atlas while it does one thing on its own (a search, a
    picture)."""
    if (declined := DECLINE.get(str(message.get("method") or ""))) is not None:
        await codex.connection.answer(message["id"], declined)
    else:
        await codex.connection.refuse(message["id"], DECLINED)


async def start_thread(
    codex: Opened,
    tools: list[JsonObject],
    instructions: str,
    *,
    disabled: JsonObject | None = None,
) -> tuple[str, str]:
    """A fresh thread on `codex` offered `tools` (Atlas's, as dynamic tools, or none), told
    `instructions` in place of Codex's own: read-only, asking nothing, keeping nothing, in its empty
    folder, with every user-configured MCP server, plugin and app switched off."""
    if disabled is None:
        disabled = disabled_extensions(await codex.connection.request("config/read", {}))
    params: JsonObject = {
        "dynamicTools": tools,
        "approvalPolicy": "never",
        "sandbox": "read-only",
        "ephemeral": True,
        "cwd": str(codex.work),
        "baseInstructions": instructions,
        "developerInstructions": "",
    }
    if disabled:
        params["config"] = disabled
    started = await codex.connection.request("thread/start", params)
    thread = cast(JsonObject, started.get("thread") or {})
    return str(thread.get("id") or ""), str(started.get("model") or model())


@asynccontextmanager
async def _open_session(
    argv: list[str],
    folder: Path,
    sign_in: SignInFolder,
    *,
    list_models: bool = False,
) -> AsyncGenerator[Opened]:
    work = folder / "work"
    work.mkdir(exist_ok=True)
    server = await codex_app_server.start(argv, environment(sign_in), work)
    connection = Connection(server)
    try:
        hello = await connection.request(
            "initialize",
            {
                "clientInfo": {"name": "atlas", "title": "Atlas", "version": "1"},
                "capabilities": {"experimentalApi": True},
            },
        )
        await connection.notify("initialized")
        found = await connection.request("account/read", {})
        account, plan, email = parse_account(found.get("account"))
        version = parse_version(hello.get("userAgent"))
        listed: tuple[model_lists.ModelChoice, ...] = ()
        if list_models and account == "chatgpt":
            with suppress(CodexBroke):
                listed = _parse_model_list(await connection.request("model/list", {}))
        yield Opened(connection, work, account, plan, email, version, listed)
    finally:
        with suppress(OSError):
            await server.close()


@asynccontextmanager
async def opened(
    codex: Path,
    folder: Path,
    sign_in: SignInFolder,
    *,
    chosen_model: str | None = None,
    effort: Effort | None = None,
) -> AsyncGenerator[Opened]:
    """The user's Codex started with its own tools off, its work folder an empty one in `folder`,
    signed in from the folder `sign_in` names, and asked who it is signed in as; ended on leaving.
    Raises OSError when it can't be started and CodexBroke when it ends or refuses before it
    answers."""
    models_path = write_models(folder, chosen_model, effort, sign_in=sign_in)
    argv = arguments(codex, models_path, chosen_model, effort, sign_in=sign_in)
    async with _open_session(argv, folder, sign_in) as session:
        yield session


@asynccontextmanager
async def opened_for_search(
    codex: Path,
    folder: Path,
    sign_in: SignInFolder,
    *,
    chosen_model: str | None = None,
) -> AsyncGenerator[Opened]:
    """Open an isolated read-only `codex app-server` with only Codex's live web search enabled."""
    models_path = write_models(
        folder, chosen_model, "low", sign_in=sign_in, but={"supports_search_tool": True}
    )
    argv = _search_arguments(codex, models_path, chosen_model, sign_in=sign_in)
    async with _open_session(argv, folder, sign_in) as session:
        yield session


@asynccontextmanager
async def opened_for_pictures(
    codex: Path,
    folder: Path,
    sign_in: SignInFolder,
    *,
    chosen_model: str | None = None,
) -> AsyncGenerator[Opened]:
    """Open an isolated read-only `codex app-server` with only Codex's own picture tool enabled,
    which Codex offers only a model said to take pictures: the turn ends before it is shown one."""
    models_path = write_models(
        folder, chosen_model, "low", sign_in=sign_in, but={"input_modalities": ["text", "image"]}
    )
    argv = _picture_arguments(codex, models_path, chosen_model, sign_in=sign_in)
    async with _open_session(argv, folder, sign_in) as session:
        yield session


@asynccontextmanager
async def opened_catalog(
    codex: Path,
    folder: Path,
    sign_in: SignInFolder,
) -> AsyncGenerator[Opened]:
    """Open Codex keeping its own model catalog so `account/read` and `model/list` return the
    live models available on this subscription."""
    argv = arguments(codex, None)
    async with _open_session(argv, folder, sign_in, list_models=True) as session:
        yield session


def parse_account(found: object) -> tuple[Account, str | None, str | None]:
    if not isinstance(found, dict):
        return "signed-out", None, None
    account = cast(JsonObject, found)
    match account.get("type"):
        case "chatgpt":
            plan, email = account.get("planType"), account.get("email")
            return (
                "chatgpt",
                plan if isinstance(plan, str) else None,
                email if isinstance(email, str) and email else None,
            )
        case "apiKey":
            return "api-key", None, None
        case other:
            logger.info("Codex is signed in to %s, not ChatGPT", other)
            return "api-key", None, None


def parse_version(user_agent: object) -> str | None:
    found = re.match(r"[^/\s]+/(\d[\w.\-+]*)", user_agent) if isinstance(user_agent, str) else None
    return found.group(1) if found else None
