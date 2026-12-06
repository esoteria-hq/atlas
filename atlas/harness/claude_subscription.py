"""Whether the profile runs on the user's own Claude subscription (chosen in Settings › Model,
`model_keys.subscription`, or by config.yaml's `model: claude-subscription`), where the user's own
Claude Code is, whether it is signed in to a Claude plan (`check`, as Settings chooses it), a
run's turn and a call beside it there when the Agent SDK (the engine's `claude` extra) and Claude
Code are installed, and what Atlas says when they aren't or of the work Claude can't do
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md); and what
Claude Code says of its own sign-in (`program`), for an app on another computer
(docs/adr/2026-12-05-a-plan-for-atlas-on-another-computer-is-set-up-there.md)."""

import asyncio
import importlib.util
import json
import logging
import os
import shutil
import sqlite3
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

from pydantic import SecretStr

from atlas import paths
from atlas.harness import subscription_choice
from atlas.harness.events import MessageComplete, RunEvent
from atlas.harness.model_errors import YourKeyNeeded
from atlas.store import model_keys
from atlas.store.vault import VaultUnavailable

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext
    from atlas.harness.openai_transport import ModelReply, ModelRequest

# What the user reads when work that isn't a chat turn has no key while chats run on Claude.
NEEDS_A_KEY = subscription_choice.NEEDS_A_KEY["claude"]
NOT_INSTALLED = (
    "Atlas can't use your Claude subscription: Claude Code isn't on this computer. Install it and"
    " run `claude` once to sign in, or choose another in Settings › Model."
)
# Starting Claude Code to read its sign-in takes about a second; a slow machine gets far longer.
_STATUS_SECONDS = 20.0
# The engine was installed without its `claude` extra, the Agent SDK a turn runs through.
NO_AGENT_SDK = (
    "Atlas can't use your Claude subscription: this Atlas was installed without what it needs for"
    " it. In Atlas's folder run `uv sync --extra claude` and restart Atlas, or choose another in"
    " Settings › Model."
)

# What the sign-in check found of the user's own Claude Code (`check`).
type SignIn = Literal[
    "signed-in",
    "no-agent-sdk",
    "not-installed",
    "not-signed-in",
    "token-refused",
    "api-account",
    "unreached",
]
# What Settings › Model says when the check finds the subscription can't run the user's chats.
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
    "token-refused": (
        "Claude didn't take that token. Run `claude setup-token` again and paste the whole token"
        " it gives."
    ),
    "api-account": (
        "Claude Code here is signed in with an API key, not a Claude plan. Run `claude`, type"
        " /login and sign in with your Claude plan, then try again."
    ),
    "unreached": "Atlas couldn't reach Claude to check. Try again in a moment.",
}

logger = logging.getLogger(__name__)

# Where Claude Code's installers put `claude` when it isn't on the engine's PATH: the native
# installer (`claude.exe` on a PC, which it leaves off the PATH), the old local install, npm's own
# folder, Homebrew and /usr/local.
INSTALL_PLACES = (
    "~/.local/bin/claude",
    "~/.local/bin/claude.exe",
    "~/.claude/local/claude",
    "~/.npm-global/bin/claude",
    "/opt/homebrew/bin/claude",
    "/usr/local/bin/claude",
)

# What the user's Claude Code may see of the engine's environment: what it needs to find the
# user's login (their home, their Claude Code folder, the token `claude setup-token` gave) and to
# run. The SDK sets its own CLAUDE_CODE_ENTRYPOINT over the engine's.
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
# A key that would bill the turn to an account instead of the user's plan: always emptied.
_NEVER = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


def chosen(database: sqlite3.Connection | None) -> bool:
    """Whether the profile's chats run on the user's Claude subscription: chosen in Settings ›
    Model, the one place the app keeps it, or by config.yaml's `model: claude-subscription`, the
    way in without the app (`subscription_choice`)."""
    return subscription_choice.chosen(database) == "claude"


def sign_in_token(database: sqlite3.Connection) -> SecretStr | None:
    """The token from `claude setup-token` the user pasted in Settings › Model; None when there is
    none or the Vault can't open it, so Claude Code signs in on its own."""
    try:
        return model_keys.subscription_token(database)
    except VaultUnavailable as error:
        logger.warning("the Claude sign-in token can't be opened: %s", error.cause)
        return None


async def check(token: SecretStr | None) -> SignIn:
    """Whether the user's own Claude Code can run their chats on a Claude plan, signed in with
    `token` when one is given: the Agent SDK installed with the engine, Claude Code installed,
    then one small turn on it (`claude_sign_in`). Atlas never reads Claude Code's login."""
    if importlib.util.find_spec("claude_agent_sdk") is None:
        return "no-agent-sdk"
    claude = users_claude()
    if claude is None:
        return "not-installed"
    # Imported only here: the Agent SDK is an optional extra the server never installs.
    from atlas.harness.claude_sign_in import signed_in

    return await signed_in(claude, token)


async def turns(
    run: "RunContext", offered: frozenset[str], request: Callable[[], "ModelRequest"]
) -> AsyncGenerator[RunEvent]:
    """The chat run's turn on the user's Claude subscription (`claude_turns`), or one
    MessageComplete saying what keeps it from starting: the Agent SDK not installed with the
    engine, or the user's own Claude Code not installed."""
    if importlib.util.find_spec("claude_agent_sdk") is None:
        yield MessageComplete("error", "", NO_AGENT_SDK, reason="your_key")
        return
    claude = users_claude()
    if claude is None:
        yield MessageComplete("error", "", NOT_INSTALLED, reason="your_key")
        return
    # Imported only here: the Agent SDK is an optional extra the server never installs.
    from atlas.harness.claude_turns import claude_turns

    async with aclosing(claude_turns(run, offered, request, claude)) as events:
        async for event in events:
            yield event


def serves(request: "ModelRequest", database: sqlite3.Connection | None) -> bool:
    """Whether a call beside a run goes to Claude: on the subscription (`chosen(database)`, read
    at each call), unless it shows a picture or offers tools to call (a run's own call, made in its
    turn on Claude); a call answering with one tool (Auto Review's) goes."""
    return chosen(database) and subscription_choice.plan_answers(request)


async def once(
    request: "ModelRequest", body: dict[str, object], database: sqlite3.Connection | None
) -> "ModelReply":
    """The call's reply from Claude (`claude_once`), `body` its Responses API call, signed in with
    the token the user pasted in `database`'s Settings when there is one. Raises YourKeyNeeded,
    saying what to install, when the Agent SDK or Claude Code isn't installed, and ModelError when
    Claude doesn't answer."""
    if importlib.util.find_spec("claude_agent_sdk") is None:
        raise YourKeyNeeded(NO_AGENT_SDK, cause="the engine's claude extra is not installed")
    claude = users_claude()
    if claude is None:
        raise YourKeyNeeded(NOT_INSTALLED, cause="Claude Code is not installed")
    from atlas.harness import claude_once

    token = None if database is None else sign_in_token(database)
    return await claude_once.reply(request, body, claude, token)


def users_claude() -> Path | None:
    """The user's own Claude Code program: `claude` on the engine's PATH, else where its installers
    put it; None when it isn't installed. Never the copy the Agent SDK bundles, which would run
    the turn on a Claude Code the user never installed."""
    if found := shutil.which("claude"):
        return Path(found)
    places = (Path(place).expanduser() for place in INSTALL_PLACES)
    return next((place for place in places if place.is_file() and os.access(place, os.X_OK)), None)


async def program(token: SecretStr | None) -> subscription_choice.Program:
    """Whether the user's own Claude Code is installed and signed in to a Claude plan, as
    `claude auth status --json` says, signed in with `token` when the user pasted one: the plan's
    own sign-in, or a token from `claude setup-token`. No turn is spent; Atlas never reads Claude
    Code's login."""
    claude = users_claude()
    if claude is None:
        return "missing"
    try:
        status = await asyncio.create_subprocess_exec(
            claude,
            "auth",
            "status",
            "--json",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=_own_environment(token),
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
    on_the_plan = status.get("loggedIn") is True and status.get("authMethod") in _ON_THE_PLAN
    return "signed-in" if on_the_plan else "signed-out"


# How `claude auth status` names a sign-in to a Claude plan: its own, or CLAUDE_CODE_OAUTH_TOKEN's.
_ON_THE_PLAN = ("claude.ai", "oauth_token")


def _own_environment(token: SecretStr | None) -> dict[str, str]:
    """The whole environment Claude Code starts with when the engine starts it itself, not through
    the Agent SDK: what `_CLAUDE_SEES` names of the engine's, and on a PC Windows's own folders,
    with no Anthropic key; signed in with `token` when the user pasted one."""
    sees = _CLAUDE_SEES.union(paths.windows_own()).difference(_NEVER)
    own = {
        name: value
        for name, value in os.environ.items()
        if name in sees or name.startswith(_CLAUDE_SEES_ALL_OF)
    }
    signed = {"CLAUDE_CODE_OAUTH_TOKEN": token.get_secret_value()} if token else {}
    return {**own, **signed}


def environment(token: SecretStr | None = None) -> dict[str, str]:
    """What the user's Claude Code is started with over the engine's environment, which the Agent
    SDK hands it whole (it can't remove a variable): every variable but `_CLAUDE_SEES` (and on a PC
    Windows's own folders) emptied, the engine's keys (the models', the apps' sign-ins, the
    Vault's) among them, and an Anthropic key always; signed in with `token`, from `claude
    setup-token`, when the user pasted one."""
    sees = _CLAUDE_SEES.union(paths.windows_own())
    hidden = {
        name: ""
        for name in os.environ
        if name not in sees and not name.startswith(_CLAUDE_SEES_ALL_OF)
    }
    signed = {"CLAUDE_CODE_OAUTH_TOKEN": token.get_secret_value()} if token else {}
    return {**hidden, **dict.fromkeys(_NEVER, ""), **signed}
