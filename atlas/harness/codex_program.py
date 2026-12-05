"""How Atlas starts the user's own Codex for a chat on their ChatGPT subscription: `codex
app-server` with every tool of Codex's own switched off, sandboxed read-only, asking nothing and
keeping nothing, in an empty folder of the profile's, its environment holding none of the engine's
keys and no OpenAI key, and the model entry Atlas pins (`MODEL_ENTRY`): Codex's own entry for the
model offers its tools only through code mode, a program Codex runs, which Atlas never starts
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
from atlas.harness import codex_app_server
from atlas.harness.codex_app_server import Connection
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
    "include_permissions_instructions": "false",
}
MODEL = "gpt-6.2-sol"
MODEL_ENTRY: JsonObject = {
    "display_name": "GPT-6.2-Sol",
    "description": "Fast, go-to model for coding and everyday work.",
    "default_reasoning_level": "low",
    "supported_reasoning_levels": [
        {"effort": "low", "description": "Fast responses with lighter reasoning"},
        {"effort": "medium", "description": "Balances speed and reasoning depth"},
        {"effort": "high", "description": "Greater reasoning depth for complex problems"},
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
    version: str | None


def environment() -> dict[str, str]:
    """The environment the user's Codex starts with: `_CODEX_SEES` of the engine's, and on a PC
    Windows's own folders, nothing else."""
    sees = _CODEX_SEES.union(paths.windows_own())
    return {
        name: value
        for name, value in os.environ.items()
        if name in sees or name.startswith(_CODEX_SEES_ALL_OF)
    }


def model() -> str:
    """The model a chat on the ChatGPT subscription runs on: config.yaml's `chatgpt_model:`, else
    the one Atlas was proven with."""
    named = config.setting("chatgpt_model")
    return str(named).strip() if isinstance(named, str) and named.strip() else MODEL


def arguments(codex: Path, models: Path) -> list[str]:
    """`codex app-server` with Codex's own tools off, reading the model entry at `models`."""
    argv = [str(codex), "app-server"]
    for feature in SWITCHED_OFF:
        argv += ["--disable", feature]
    settings = {
        **_SETTINGS,
        "model_catalog_json": json.dumps(str(models)),
        "model": json.dumps(model()),
    }
    for name, value in settings.items():
        argv += ["-c", f"{name}={value}"]
    return argv


def write_models(folder: Path) -> Path:
    """The model entry Codex reads, written in `folder`."""
    models = folder / "models.json"
    entry = {"slug": model(), **MODEL_ENTRY}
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


async def start_thread(
    codex: Opened, tools: list[JsonObject], instructions: str
) -> tuple[str, str]:
    """A fresh thread on `codex` offered `tools` (Atlas's, as dynamic tools, or none), told
    `instructions` in place of Codex's own: read-only, asking nothing, keeping nothing, in its empty
    folder."""
    started = await codex.connection.request(
        "thread/start",
        {
            "dynamicTools": tools,
            "approvalPolicy": "never",
            "sandbox": "read-only",
            "ephemeral": True,
            "cwd": str(codex.work),
            "baseInstructions": instructions,
        },
    )
    thread = cast(JsonObject, started.get("thread") or {})
    return str(thread.get("id") or ""), str(started.get("model") or model())


@asynccontextmanager
async def opened(codex: Path, folder: Path) -> AsyncGenerator[Opened]:
    """The user's Codex started with its own tools off, its work folder an empty one in `folder`,
    and asked who it is signed in as; ended on leaving. Raises OSError when it can't be started and
    CodexBroke when it ends or refuses before it answers."""
    work = folder / "work"
    work.mkdir(exist_ok=True)
    argv = arguments(codex, write_models(folder))
    server = await codex_app_server.start(argv, environment(), work)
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
        account, plan = _account(found.get("account"))
        yield Opened(connection, work, account, plan, _version(hello.get("userAgent")))
    finally:
        with suppress(OSError):
            await server.close()


def _account(found: object) -> tuple[Account, str | None]:
    if not isinstance(found, dict):
        return "signed-out", None
    account = cast(JsonObject, found)
    match account.get("type"):
        case "chatgpt":
            plan = account.get("planType")
            return "chatgpt", str(plan) if isinstance(plan, str) else None
        case "apiKey":
            return "api-key", None
        case other:
            logger.info("Codex is signed in to %s, not ChatGPT", other)
            return "api-key", None


def _version(user_agent: object) -> str | None:
    found = re.match(r"[^/\s]+/(\d[\w.\-+]*)", user_agent) if isinstance(user_agent, str) else None
    return found.group(1) if found else None
