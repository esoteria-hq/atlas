"""Which of the user's own subscriptions, if any, the profile's chats run on.

See docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md and
docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md."""

import asyncio
import logging
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import SecretStr

from atlas import config, paths
from atlas.harness.model_errors import YourKeyNeeded
from atlas.store import model_keys
from atlas.store.model_keys import SignInFolder, SubscriptionName

if TYPE_CHECKING:
    from atlas.harness.events import RunFailure
    from atlas.harness.openai_transport import ModelRequest
    from atlas.harness.own_model import OwnModel

logger = logging.getLogger(__name__)
_SIGN_OUT_SECONDS = 30.0

# A subscription's program on the engine's computer: not installed, installed but not signed in to
# the plan (a key's sign-in counts as not), or signed in to it.
type Program = Literal["missing", "signed-out", "signed-in"]


@dataclass(frozen=True)
class PlanAccount:
    """Who a plan's program says it is signed in as, in the user's words: the account's email
    and the plan ("Claude Max 20x", "ChatGPT Plus"), each None when the program doesn't say (a
    pasted Claude token names neither). Never a token."""

    email: str | None
    plan: str | None


# What a plan's program says of one sign-in: not installed, not signed in to the plan, or signed
# in as the account it names.
type Found = Literal["missing", "signed-out"] | PlanAccount


def state(found: Found) -> Program:
    return "signed-in" if isinstance(found, PlanAccount) else found


# Why a plan's program didn't sign out of Atlas's own folder: it isn't installed, it didn't start,
# it didn't end in time, or it ended in an error.
type NotSignedOut = Literal["missing", "didnt-start", "hung", "failed"]


async def sign_out(
    program: Path | None, argv: list[str], environment: Mapping[str, str]
) -> NotSignedOut | None:
    """Why the plan's `program`, started with `argv` from the folder its `environment` names for
    Atlas alone, didn't sign out, each logged; None when it did."""
    if program is None:
        logger.warning("a plan's program isn't installed to sign out of Atlas's own folder")
        return "missing"
    try:
        started = await asyncio.create_subprocess_exec(
            program,
            *argv,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            env=dict(environment),
            cwd=paths.atlas_home(),
        )
    except OSError as error:
        logger.warning("%s's sign-out didn't start: %s", program.name, error)
        return "didnt-start"
    try:
        async with asyncio.timeout(_SIGN_OUT_SECONDS):
            ended = await started.wait()
    except TimeoutError:
        started.kill()
        await started.wait()
        logger.warning("%s's sign-out didn't end in time", program.name)
        return "hung"
    if ended != 0:
        logger.warning("%s's sign-out ended with %s", program.name, ended)
        return "failed"
    return None


# The model choices in the profile's config.yaml that run chat turns on a subscription.
IN_CONFIG: dict[str, SubscriptionName] = {
    "claude-subscription": "claude",
    "chatgpt-subscription": "chatgpt",
}

# A plan's program signed out of Atlas's own folder (`paths.plan_sign_in_dir`): signing in again
# goes through Settings, never the program's own sign-in, which would sign in the user's terminal.
ATLAS_SIGNED_OUT: dict[SubscriptionName, str] = {
    "claude": (
        "The Claude account you signed in to for Atlas alone is signed out. In Settings › Language,"
        " choose Use a different account and sign in again."
    ),
    "chatgpt": (
        "The ChatGPT account you signed in to for Atlas alone is signed out. In Settings ›"
        " Language, choose Use a different account and sign in again."
    ),
}

# A plan's program signed in from Atlas's own folder with an API key, not the plan: signing in again
# goes through Settings, never the program's own sign-in, which would sign in the user's terminal.
ATLAS_ON_AN_API_KEY: dict[SubscriptionName, str] = {
    "claude": (
        "The account you signed in to for Atlas alone is an API key's, not a Claude plan's. In"
        " Settings › Language, choose Use a different account and sign in with your Claude plan."
    ),
    "chatgpt": (
        "The account you signed in to for Atlas alone is an API key's, not a ChatGPT plan's. In"
        " Settings › Language, choose Use a different account and sign in with ChatGPT."
    ),
}


def plan_of(model: str) -> SubscriptionName | None:
    """The plan that runs `model`, as a chat's own choice names it; None for a key's or a server's
    model."""
    name = model.strip().lower()
    if not name or "/" in name:
        return None
    if name.startswith("claude-") or name in {"claude", "sonnet", "opus", "haiku"}:
        return "claude"
    if name.startswith(("gpt-", "o1", "o3", "o4", "codex")):
        return "chatgpt"
    return None


def atlas_folder_gone(name: SubscriptionName, sign_in: SignInFolder | SecretStr) -> bool:
    """Whether the plan's program would sign in from Atlas's own folder, which no sign-in has made
    yet, Forget everything deleted, or Forget everything kept with its sign-out still due
    (`paths.plan_sign_out_due`): it is signed out there, and nothing starts the program, which
    would make the folder afresh, open to other programs, and on a Mac sign Claude Code in again
    from the Keychain entry it keeps for that folder, or run on an account Atlas was told to
    forget."""
    return sign_in == "atlas" and (
        not paths.plan_sign_in_dir(name).is_dir() or paths.plan_sign_out_due(name).exists()
    )


def signed_in_again(name: SubscriptionName) -> None:
    """The user signed in for Atlas alone again (Use a different account), so a sign-out Forget
    everything left due no longer keeps the program from Atlas's own folder."""
    paths.plan_sign_out_due(name).unlink(missing_ok=True)


def failure(
    name: SubscriptionName,
    failures: Mapping[str, tuple[str, "RunFailure"]],
    kind: str | None,
    sign_in: SignInFolder | SecretStr,
    not_finished: str,
) -> tuple[str, "RunFailure"]:
    """What the user reads when a turn on the plan failed as its program's `kind` says, from
    `failures` (`not_finished` for any other), and whose it is to fix: signed out of Atlas's own
    folder, to sign in again from Settings, never with the program's own sign-in."""
    said, why = failures.get(kind or "", (not_finished, "other"))
    if why == "your_key" and sign_in == "atlas":
        return ATLAS_SIGNED_OUT[name], why
    return said, why


NEEDS_A_KEY: dict[SubscriptionName, str] = {
    "claude": (
        "On your Claude subscription Atlas does most of its work, and this still needs an AI key."
        " Add one in Settings › Language."
    ),
    "chatgpt": (
        "On your ChatGPT subscription Atlas does most of its work, and this still needs an AI key."
        " Add one in Settings › Language."
    ),
}


CODING_NEEDS_A_KEY: dict[SubscriptionName, str] = {
    "claude": (
        "On your Claude subscription Atlas does most of its work, but a coding job still needs an"
        " AI key: Atlas's coding agent calls the model itself, which your subscription can't"
        " serve. Add one in Settings › Language."
    ),
    "chatgpt": (
        "On your ChatGPT subscription Atlas does most of its work, but a coding job still needs an"
        " AI key: Atlas's coding agent calls the model itself, which your subscription can't"
        " serve. Add one in Settings › Language."
    ),
}


def in_config() -> SubscriptionName | None:
    """The subscription config.yaml's `model:` line names, which Settings can't undo."""
    return IN_CONFIG.get(str(config.setting("model")))


def chosen(database: sqlite3.Connection | None) -> SubscriptionName | None:
    """The subscription the profile's chats run on: config.yaml's line first, else Settings'
    choice; None on a key."""
    if named := in_config():
        return named
    subscription = model_keys.subscription(database) if database is not None else None
    return subscription.name if subscription else None


def needs_a_key(database: sqlite3.Connection | None) -> str | None:
    """What a model call with no key says while the chats run on a subscription; None on a key."""
    on = chosen(database)
    return NEEDS_A_KEY[on] if on else None


def coding_needs_a_key(database: sqlite3.Connection | None) -> str | None:
    """What a coding job with no key says while the chats run on a subscription; None on a key."""
    on = chosen(database)
    return CODING_NEEDS_A_KEY[on] if on else None


def unseen(
    database: sqlite3.Connection | None, own: "OwnModel | None", *, atlas_key: bool
) -> str | None:
    """Why a call that shows a picture has nowhere to go, in the user's words. Both Claude and
    ChatGPT Codex subscriptions take inline images, so a subscription never blocks a look."""
    on = chosen(database)
    if on is None or on in {"claude", "chatgpt"} or atlas_key:
        return None
    words = NEEDS_A_KEY[on]
    try:
        return words if own is None or own.transport() is None else None
    except YourKeyNeeded:
        return words


def plan_answers(request: "ModelRequest", *, allows_picture: bool = False) -> bool:
    """Whether a subscription can make a call beside a run: not one that offers tools to call (a
    run's own call, made in its turn there), and a picture only on a subscription that takes one;
    a call answering with one tool (Auto Review's) it can."""
    if request.picture is not None and not allows_picture:
        return False
    callable_tools = [tool for tool in request.tools if tool.get("type") == "function"]
    return not request.calls_allowed or len(callable_tools) <= 1
