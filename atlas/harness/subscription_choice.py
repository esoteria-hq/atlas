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

from atlas import config, paths
from atlas.store import model_keys
from atlas.store.model_keys import SubscriptionName

if TYPE_CHECKING:
    from atlas.harness.openai_transport import ModelRequest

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


async def sign_out(program: Path | None, argv: list[str], environment: Mapping[str, str]) -> bool:
    """Whether the plan's `program`, started with `argv` from the folder its `environment` names
    for Atlas alone, signed out: False when it isn't installed, didn't start, failed or hung, each
    logged."""
    if program is None:
        logger.warning("a plan's program isn't installed to sign out of Atlas's own folder")
        return False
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
        return False
    try:
        async with asyncio.timeout(_SIGN_OUT_SECONDS):
            ended = await started.wait()
    except TimeoutError:
        started.kill()
        await started.wait()
        logger.warning("%s's sign-out didn't end in time", program.name)
        return False
    if ended != 0:
        logger.warning("%s's sign-out ended with %s", program.name, ended)
    return ended == 0


# The model choices in the profile's config.yaml that run chat turns on a subscription.
IN_CONFIG: dict[str, SubscriptionName] = {
    "claude-subscription": "claude",
    "chatgpt-subscription": "chatgpt",
}

# A plan's program signed out of Atlas's own folder (`paths.plan_sign_in_dir`): signing in again
# goes through Settings, never the program's own sign-in, which would sign in the user's terminal.
ATLAS_SIGNED_OUT: dict[SubscriptionName, str] = {
    "claude": (
        "The Claude account you signed in to for Atlas alone is signed out. In Settings › Model,"
        " choose Use a different account and sign in again."
    ),
    "chatgpt": (
        "The ChatGPT account you signed in to for Atlas alone is signed out. In Settings › Model,"
        " choose Use a different account and sign in again."
    ),
}

NEEDS_A_KEY: dict[SubscriptionName, str] = {
    "claude": (
        "On your Claude subscription Atlas does most of its work, and this still needs an AI key."
        " Add one in Settings › Model."
    ),
    "chatgpt": (
        "On your ChatGPT subscription Atlas does most of its work, and this still needs an AI key."
        " Add one in Settings › Model."
    ),
}


CODING_NEEDS_A_KEY: dict[SubscriptionName, str] = {
    "claude": (
        "On your Claude subscription Atlas does most of its work, but a coding job still needs an"
        " AI key: Atlas's coding agent calls the model itself, which your subscription can't"
        " serve. Add one in Settings › Model."
    ),
    "chatgpt": (
        "On your ChatGPT subscription Atlas does most of its work, but a coding job still needs an"
        " AI key: Atlas's coding agent calls the model itself, which your subscription can't"
        " serve. Add one in Settings › Model."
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


def plan_answers(request: "ModelRequest") -> bool:
    """Whether a subscription can make a call beside a run: not one that shows a picture, nor one
    that offers tools to call (a run's own call, made in its turn there); a call answering with
    one tool (Auto Review's) it can."""
    if request.picture is not None:
        return False
    callable_tools = [tool for tool in request.tools if tool.get("type") == "function"]
    return not request.calls_allowed or len(callable_tools) <= 1
