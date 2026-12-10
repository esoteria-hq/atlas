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
from atlas.harness import codex_app_server
from atlas.harness.codex_app_server import Connection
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
        {"effort": "xhigh", "description": "Maximum reasoning depth for the hardest problems"},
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
    "use_responses_lite": True,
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


def reasoning_effort(effort: Effort | None) -> Literal["low", "medium", "high", "xhigh"]:
    """Map Atlas's Effort into Codex's supported reasoning effort levels."""
    if effort in (None, "none", "minimal", "low"):
        return "low"
    if effort == "medium":
        return "medium"
    if effort in ("xhigh", "max"):
        return "xhigh"
    return "high"


def arguments(
    codex: Path,
    models: Path,
    chosen_model: str | None = None,
    effort: Effort | None = None,
) -> list[str]:
    """`codex app-server` with Codex's own tools off, reading the model entry at `models`."""
    argv = [str(codex), "app-server"]
    for feature in SWITCHED_OFF:
        argv += ["--disable", feature]
    settings = {
        **_SETTINGS,
        "model_catalog_json": json.dumps(str(models)),
        "model": json.dumps(model(chosen_model)),
        "model_reasoning_effort": json.dumps(reasoning_effort(effort)),
    }
    for name, value in settings.items():
        argv += ["-c", f"{name}={value}"]
    return argv


def write_models(
    folder: Path, chosen_model: str | None = None, effort: Effort | None = None
) -> Path:
    """The model entry Codex reads, written in `folder`."""
    models = folder / "models.json"
    entry = {
        "slug": model(chosen_model),
        **MODEL_ENTRY,
        "default_reasoning_level": reasoning_effort(effort),
    }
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
    work = folder / "work"
    work.mkdir(exist_ok=True)
    argv = arguments(codex, write_models(folder, chosen_model, effort), chosen_model, effort)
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
        yield Opened(connection, work, account, plan, email, version)
    finally:
        with suppress(OSError):
            await server.close()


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
