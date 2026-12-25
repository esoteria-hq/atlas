"""Whether the profile runs on the user's own Claude subscription (chosen in Settings › Language,
`model_keys.subscription`, or by config.yaml's `model: claude-subscription`), where the user's own
Claude Code is, whether it is signed in to a Claude plan (`check`, as Settings chooses it), a
run's turn and a call beside it there when the Agent SDK (the engine's `claude` extra) and Claude
Code are installed, and what Atlas says when they aren't or of the work Claude can't do
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md); what
Claude Code says of its own sign-in (`program`): the account and plan it names, for the user to
see which one Atlas runs on; and which sign-in every start of Claude Code takes (`signed_in_with`):
its own, the one it keeps in Atlas's own folder for an account for Atlas alone, or a pasted token
(docs/adr/2026-12-05-a-plan-for-atlas-on-another-computer-is-set-up-there.md,
docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md)."""

import asyncio
import importlib.util
import json
import logging
import os
import sqlite3
import tempfile
import time
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

from pydantic import SecretStr

from atlas import paths
from atlas.harness import model_lists, subscription_choice
from atlas.harness.events import MessageComplete, RunEvent
from atlas.harness.model_errors import YourKeyNeeded
from atlas.harness.subscription_choice import Found, NotSignedOut, PlanAccount
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.model_keys import SignInFolder
from atlas.store.vault import VaultUnavailable

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext
    from atlas.harness.openai_transport import ModelReply, ModelRequest
    from atlas.harness.side_workers import SideCallPool

NEEDS_A_KEY = subscription_choice.NEEDS_A_KEY["claude"]
NOT_INSTALLED = (
    "Atlas can't use your Claude subscription: Claude Code isn't on this computer. Install it and"
    " run `claude` once to sign in, or choose another in Settings › Language."
)
# Signing in with `claude` would sign in the user's terminal, not Atlas's own folder.
ATLAS_NOT_INSTALLED = (
    "Atlas can't use the Claude account you signed in to for Atlas alone: Claude Code isn't on"
    " this computer. Install it again, then in Settings › Language choose Use a different account"
    " and sign in."
)
# Starting Claude Code to read its sign-in takes about a second; a slow machine gets far longer.
_STATUS_SECONDS = 20.0
_MODELS_SECONDS = 12.0
_MODELS_TTL_SECONDS = 600.0
_models_cache: dict[str, tuple[float, tuple[model_lists.ModelChoice, ...]]] = {}


def clear_models_cache() -> None:
    _models_cache.clear()


def parse_sdk_models(raw: object) -> tuple[model_lists.ModelChoice, ...]:
    """Parse Claude Agent SDK's `get_server_info()["models"]` into ModelChoice items."""
    if not isinstance(raw, list):
        return ()
    entries = [
        cast(dict[str, object], item) for item in cast(list[object], raw) if isinstance(item, dict)
    ]
    default_id: str | None = None
    for item in entries:
        if item.get("value") == "default":
            resolved = item.get("resolvedModel")
            if isinstance(resolved, str) and resolved.strip():
                default_id = resolved.strip()
                break
    by_id: dict[str, model_lists.ModelChoice] = {}
    order: list[str] = []
    for item in entries:
        value = item.get("value")
        resolved = item.get("resolvedModel")
        model_id = (
            resolved.strip()
            if isinstance(resolved, str) and resolved.strip()
            else value.strip()
            if isinstance(value, str) and value.strip() and value.strip() != "default"
            else None
        )
        if not model_id:
            continue
        display = item.get("displayName")
        shown = (
            display.strip()
            if isinstance(display, str)
            and display.strip()
            and not (value == "default" and display.strip().lower().startswith("default"))
            else None
        )
        efforts = model_lists.map_efforts(item.get("supportedEffortLevels"))
        recommended = bool(model_id == default_id or value == "default")
        existing = by_id.get(model_id)
        if existing is None:
            order.append(model_id)
            by_id[model_id] = model_lists.ModelChoice(model_id, shown, recommended, efforts)
        else:
            by_id[model_id] = model_lists.ModelChoice(
                model_id,
                shown or existing.shown,
                existing.recommended or recommended,
                efforts or existing.efforts,
            )
    return tuple(by_id[model_id] for model_id in order)


async def models(
    sign_in: "ClaudeSignIn", *, refresh: bool = False
) -> tuple[model_lists.ModelChoice, ...]:
    """Live models available on the signed-in Claude Code account, cached with a short TTL."""
    if importlib.util.find_spec("claude_agent_sdk") is None:
        return ()
    claude = users_claude()
    if claude is None:
        return ()
    cache_key = "token" if isinstance(sign_in, SecretStr) else sign_in
    now = time.monotonic()  # real clock: cache expiry for Claude Code model list
    if not refresh:
        cached = _models_cache.get(cache_key)
        if cached is not None and now - cached[0] < _MODELS_TTL_SECONDS:
            return cached[1]
    from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, ClaudeSDKError

    info: object = None
    try:
        with tempfile.TemporaryDirectory(prefix="atlas-claude-models-") as work:
            options = ClaudeAgentOptions(
                cli_path=str(claude),
                cwd=work,
                env=environment(sign_in),
            )
            async with (
                asyncio.timeout(_MODELS_SECONDS),
                ClaudeSDKClient(options=options) as client,
            ):
                info = await client.get_server_info()
    except (OSError, TimeoutError, ClaudeSDKError) as error:
        logger.info("Claude Code couldn't be asked for its models: %s", type(error).__name__)
        return ()
    raw_models = cast(dict[str, object], info).get("models") if isinstance(info, dict) else None
    listed = parse_sdk_models(raw_models)
    if listed:
        _models_cache[cache_key] = (now, listed)
    return listed


# The engine was installed without its `claude` extra, the Agent SDK a turn runs through.
NO_AGENT_SDK = (
    "Atlas can't use your Claude subscription: this Atlas was installed without what it needs for"
    " it. In Atlas's folder run `uv sync --extra claude` and restart Atlas, or choose another in"
    " Settings › Language."
)

type ClaudeSignIn = SignInFolder | SecretStr

type SignIn = Literal[
    "signed-in",
    "no-agent-sdk",
    "not-installed",
    "atlas-not-installed",
    "not-signed-in",
    "atlas-signed-out",
    "token-refused",
    "api-account",
    "atlas-api-account",
    "unreached",
]
SIGN_IN_WORDS: dict[SignIn, str] = {
    "no-agent-sdk": (
        "This Atlas was installed without what it needs to run on your Claude plan. In Atlas's"
        " folder run `uv sync --extra claude`, restart Atlas, then try again."
    ),
    "not-installed": (
        "Atlas can't find Claude Code on this computer. Install Claude Code, run `claude` once to"
        " sign in with your Claude plan, then try again."
    ),
    "not-signed-in": (
        "Claude Code isn't signed in. Run `claude` once on this computer to sign in with your"
        " Claude plan, then try again. On a server, run `claude setup-token` and paste the token"
        " it gives below."
    ),
    "atlas-not-installed": ATLAS_NOT_INSTALLED,
    "atlas-signed-out": subscription_choice.ATLAS_SIGNED_OUT["claude"],
    "token-refused": (
        "Claude didn't take that token. Run `claude setup-token` again and paste the whole token"
        " it gives."
    ),
    "api-account": (
        "Claude Code here is signed in with an API key, not a Claude plan. Run `claude`, type"
        " /login and sign in with your Claude plan, then try again."
    ),
    "atlas-api-account": subscription_choice.ATLAS_ON_AN_API_KEY["claude"],
    "unreached": "Atlas couldn't reach Claude to check. Try again in a moment.",
}

logger = logging.getLogger(__name__)

# Claude Code's install places; its native installer leaves `claude.exe` off the PATH.
INSTALL_PLACES = (
    "~/.local/bin/claude",
    "~/.local/bin/claude.exe",
    "~/.claude/local/claude",
    "~/.npm-global/bin/claude",
    "/opt/homebrew/bin/claude",
    "/usr/local/bin/claude",
)

# The SDK sets its own CLAUDE_CODE_ENTRYPOINT over the engine's.
_CLAUDE_SEES = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "SHELL",
        "TMPDIR",
        "TERM",
        "LANG",
        "CLAUDE_CONFIG_DIR",
        # The folder Claude Code names its Keychain entry for on a Mac; empty, its own default's.
        "CLAUDE_SECURESTORAGE_CONFIG_DIR",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "CLAUDE_CODE_ENTRYPOINT",
        # Behind a company proxy or certificate, Claude Code reaches Anthropic only through them.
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
    }
)
_CLAUDE_SEES_ALL_OF = ("LC_", "XDG_")
# Either would bill the turn to an API account instead of the user's plan.
_NEVER = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
# Claude Code would name each session with a model call of its own, on the user's plan, and Atlas
# never shows that name.
_UNNAMED = {"CLAUDE_CODE_DISABLE_TERMINAL_TITLE": "1"}


def chosen(database: sqlite3.Connection | None) -> bool:
    """Whether the profile's chats run on the user's Claude subscription: chosen in Settings ›
    Model, the one place the app keeps it, or by config.yaml's `model: claude-subscription`, the
    way in without the app (`subscription_choice`)."""
    return subscription_choice.chosen(database) == "claude"


def signed_in_with(database: sqlite3.Connection) -> ClaudeSignIn:
    """How Claude Code signs in for the Claude subscription (primary or backup): the token the user
    pasted (Claude Code's own sign-in when the Vault can't open it), Atlas's own folder, or Claude
    Code's own sign-in, as with config.yaml's line and no choice made."""
    chosen = waterfall_store.subscription_for(database, "claude")
    if chosen is None:
        return "program"
    match chosen.sign_in:
        case "token":
            try:
                return waterfall_store.token_for(database, "claude") or "program"
            except VaultUnavailable as error:
                logger.warning("the Claude sign-in token can't be opened: %s", error.cause)
                return "program"
        case folder:
            return folder


async def check(sign_in: ClaudeSignIn) -> SignIn:
    """Whether the user's own Claude Code can run their chats on a Claude plan, signed in as
    `sign_in` says: the Agent SDK installed with the engine, Claude Code installed, then one small
    turn on it (`claude_sign_in`)."""
    if importlib.util.find_spec("claude_agent_sdk") is None:
        return "no-agent-sdk"
    claude = users_claude()
    if claude is None:
        return "atlas-not-installed" if sign_in == "atlas" else "not-installed"
    if subscription_choice.atlas_folder_gone("claude", sign_in):
        return "atlas-signed-out"
    # Imported only here: the Agent SDK is an optional extra the server never installs.
    from atlas.harness.claude_sign_in import signed_in

    return await signed_in(claude, sign_in)


async def turns(
    run: "RunContext",
    offered: frozenset[str],
    request: Callable[[], "ModelRequest"],
    *,
    allow_failover: bool = False,
) -> AsyncGenerator[RunEvent]:
    """The chat run's turn on the user's Claude subscription (`claude_turns`), or one
    MessageComplete saying what keeps it from starting: the Agent SDK not installed with the
    engine, or the user's own Claude Code not installed."""
    if importlib.util.find_spec("claude_agent_sdk") is None:
        yield MessageComplete("error", "", NO_AGENT_SDK, reason="your_key")
        return
    claude = users_claude()
    if claude is None:
        said = not_installed(signed_in_with(run.connection))
        yield MessageComplete("error", "", said, reason="your_key")
        return
    # Imported only here: the Agent SDK is an optional extra the server never installs.
    from atlas.harness.claude_turns import claude_turns

    async with aclosing(
        claude_turns(run, offered, request, claude, allow_failover=allow_failover)
    ) as events:
        async for event in events:
            yield event


def serves(request: "ModelRequest", database: sqlite3.Connection | None) -> bool:
    """Whether a call beside a run goes to Claude: on the subscription (`chosen(database)`, read
    at each call), including inline-image vision calls and one-tool Auto Review calls, unless it
    offers multiple tools to call (a run's own call, made in its turn on Claude)."""
    return chosen(database) and subscription_choice.plan_answers(request, allows_picture=True)


async def once(
    request: "ModelRequest",
    body: dict[str, object],
    database: sqlite3.Connection | None,
    *,
    side_pool: "SideCallPool | None" = None,
    model_override: str | None = None,
) -> "ModelReply":
    """The call's reply from Claude (`claude_once`), `body` its Responses API call, signed in as
    `database`'s Settings chose (`signed_in_with`). Raises YourKeyNeeded, saying what to install,
    when the Agent SDK or Claude Code isn't installed, and ModelError when Claude doesn't
    answer."""
    if importlib.util.find_spec("claude_agent_sdk") is None:
        raise YourKeyNeeded(NO_AGENT_SDK, cause="the engine's claude extra is not installed")
    sign_in = "program" if database is None else signed_in_with(database)
    claude = users_claude()
    if claude is None:
        raise YourKeyNeeded(not_installed(sign_in), cause="Claude Code is not installed")
    from atlas.harness import claude_once
    from atlas.harness.fast_side_calls import claude_side_model

    if subscription_choice.atlas_folder_gone("claude", sign_in):
        words = SIGN_IN_WORDS["atlas-signed-out"]
        raise YourKeyNeeded(words, cause="Atlas's own Claude Code folder is gone")
    chosen_sub = (
        waterfall_store.subscription_for(database, "claude") if database is not None else None
    )
    chosen_model = chosen_sub.model if chosen_sub else None
    model = model_override or claude_side_model(request, chosen_model)
    return await claude_once.reply_to(
        request,
        body,
        claude_once.ClaudeTarget(claude, sign_in, chosen_model=model, side_pool=side_pool),
    )


def not_installed(sign_in: ClaudeSignIn) -> str:
    """What the user reads when Claude Code isn't installed, signed in as `sign_in` says: for
    Atlas's own folder, to sign in again from Settings, never with `claude`."""
    return ATLAS_NOT_INSTALLED if sign_in == "atlas" else NOT_INSTALLED


def users_claude() -> Path | None:
    """The user's own Claude Code program: `claude` on the engine's PATH, else where its installers
    put it; None when it isn't installed. Never the copy the Agent SDK bundles, which would run
    the turn on a Claude Code the user never installed."""
    return paths.users_program("claude", INSTALL_PLACES)


async def program(sign_in: ClaudeSignIn) -> Found:
    """Whether the user's own Claude Code is installed and signed in to a Claude plan, signed in
    as `sign_in` says, and as whom, as `claude auth status --json` says: the account's email and
    plan for a sign-in of its own, neither for a pasted token. Atlas's own folder not made yet is
    signed out, with nothing started. No turn is spent; Atlas reads only what Claude Code prints of
    itself, never its login. The email is never logged."""
    claude = users_claude()
    if claude is None:
        return "missing"
    if subscription_choice.atlas_folder_gone("claude", sign_in):
        return "signed-out"
    try:
        status = await asyncio.create_subprocess_exec(
            claude,
            "auth",
            "status",
            "--json",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=own_environment(sign_in),
            cwd=Path.home(),
        )
    except OSError:
        return "missing"
    try:
        async with asyncio.timeout(_STATUS_SECONDS):
            said, _ = await status.communicate()
    except TimeoutError:
        status.kill()
        await status.wait()
        logger.warning("Claude Code's sign-in status didn't answer in time")
        return "signed-out"
    try:
        found: object = json.loads(said)
    except ValueError:
        return "signed-out"
    if not isinstance(found, dict):
        return "signed-out"
    status = cast(dict[str, object], found)
    if status.get("loggedIn") is not True or status.get("authMethod") not in _ON_THE_PLAN:
        return "signed-out"
    email = status.get("email")
    return PlanAccount(email if isinstance(email, str) and email else None, plan_words(status))


async def sign_out_for_atlas() -> NotSignedOut | None:
    """Why Claude Code didn't sign out of Atlas's own folder, as Forget everything has it do; None
    when it did: on a Mac it deletes the Keychain entry it named for that folder too. The login
    the user's terminal uses stays."""
    return await subscription_choice.sign_out(
        users_claude(), ["auth", "logout"], own_environment("atlas")
    )


# How `claude auth status` names a sign-in to a Claude plan: its own, or CLAUDE_CODE_OAUTH_TOKEN's.
_ON_THE_PLAN = ("claude.ai", "oauth_token")
# Claude's plans as Anthropic sells them, by `claude auth status`'s `subscriptionType`, and the
# Max plan's two sizes by its `planTier`.
_PLANS = {
    "pro": "Claude Pro",
    "max": "Claude Max",
    "team": "Claude Team",
    "enterprise": "Claude Enterprise",
}
_MAX_TIERS = {"max_5x": "Claude Max 5x", "max_20x": "Claude Max 20x"}


def plan_words(status: dict[str, object]) -> str | None:
    """The Claude plan `claude auth status` names, as Anthropic sells it ("Claude Max 20x"); None
    when it names none, as for a pasted token, or one Atlas doesn't know."""
    tier, kind = status.get("planTier"), status.get("subscriptionType")
    if isinstance(tier, str) and tier in _MAX_TIERS:
        return _MAX_TIERS[tier]
    return _PLANS.get(kind) if isinstance(kind, str) else None


def _signed(sign_in: ClaudeSignIn) -> dict[str, str]:
    """What signs Claude Code in as `sign_in` says, over the engine's own environment: a pasted
    token, or Atlas's own folder with no token of the engine's over it."""
    match sign_in:
        case SecretStr():
            return {"CLAUDE_CODE_OAUTH_TOKEN": sign_in.get_secret_value()}
        case "atlas":
            # On a Mac Claude Code keeps its login in the Keychain, in an entry named for
            # CLAUDE_SECURESTORAGE_CONFIG_DIR when set: empty or the engine's own, it would be the
            # terminal's (read in Claude Code 2.1.335's code).
            folder = str(paths.plan_sign_in_dir("claude"))
            return {
                "CLAUDE_CONFIG_DIR": folder,
                "CLAUDE_SECURESTORAGE_CONFIG_DIR": folder,
                "CLAUDE_CODE_OAUTH_TOKEN": "",
            }
        case "program":
            return {}


def own_environment(sign_in: ClaudeSignIn) -> dict[str, str]:
    """The whole environment Claude Code starts with when the engine starts it itself, not through
    the Agent SDK: what `_CLAUDE_SEES` names of the engine's, and on a PC Windows's own folders,
    with no Anthropic key; signed in as `sign_in` says."""
    sees = _CLAUDE_SEES.union(paths.windows_own()).difference(_NEVER)
    own = {
        name: value
        for name, value in os.environ.items()
        if name in sees or name.startswith(_CLAUDE_SEES_ALL_OF)
    }
    merged = {**own, **_signed(sign_in)}
    # An empty token is no sign-in; any other variable set empty means what it does through the
    # Agent SDK (`environment`), so Settings and the chats read the same Keychain entry.
    if not merged.get("CLAUDE_CODE_OAUTH_TOKEN", "x"):
        del merged["CLAUDE_CODE_OAUTH_TOKEN"]
    return merged


def environment(sign_in: ClaudeSignIn = "program") -> dict[str, str]:
    """What the user's Claude Code is started with over the engine's environment, which the Agent
    SDK hands it whole (it can't remove a variable): every variable but `_CLAUDE_SEES` (and on a PC
    Windows's own folders) emptied, the engine's keys (the models', the apps' sign-ins, the
    Vault's) among them, and an Anthropic key always; signed in as `sign_in` says: a token from
    `claude setup-token` the user pasted, or Atlas's own folder."""
    sees = _CLAUDE_SEES.union(paths.windows_own())
    hidden = {
        name: ""
        for name in os.environ
        if name not in sees and not name.startswith(_CLAUDE_SEES_ALL_OF)
    }
    return {**hidden, **dict.fromkeys(_NEVER, ""), **_UNNAMED, **_signed(sign_in)}
