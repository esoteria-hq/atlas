"""Which of the user's own subscriptions, if any, the profile's chats run on.

See docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md and
docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md."""

import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from atlas import config
from atlas.store import model_keys
from atlas.store.model_keys import SubscriptionName

if TYPE_CHECKING:
    from atlas.harness.openai_transport import ModelRequest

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


# The model choices in the profile's config.yaml that run chat turns on a subscription.
IN_CONFIG: dict[str, SubscriptionName] = {
    "claude-subscription": "claude",
    "chatgpt-subscription": "chatgpt",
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
