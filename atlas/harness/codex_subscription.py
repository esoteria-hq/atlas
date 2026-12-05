"""Whether the profile runs on the user's own ChatGPT subscription (chosen in Settings › Model,
`model_keys.subscription`, or by config.yaml's `model: chatgpt-subscription`), where the user's own
Codex is, whether it is signed in with ChatGPT (`check`, as Settings chooses it, and `program`, for
an app on another computer), a run's turn and a call beside it there when Codex is installed, and
what Atlas says when it isn't
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md,
docs/adr/2026-12-05-a-plan-for-atlas-on-another-computer-is-set-up-there.md)."""

import asyncio
import logging
import os
import shutil
import sqlite3
import tempfile
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from atlas import paths
from atlas.harness import codex_program, subscription_choice
from atlas.harness.codex_app_server import CodexBroke
from atlas.harness.events import MessageComplete, RunEvent
from atlas.harness.model_errors import YourKeyNeeded

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext
    from atlas.harness.openai_transport import ModelReply, ModelRequest

# What the user reads when work that isn't a chat turn has no key while chats run on ChatGPT.
NEEDS_A_KEY = subscription_choice.NEEDS_A_KEY["chatgpt"]
# Codex's own installer at the version Atlas was proven with: it puts Codex in ~/.local/bin, where
# the app installs it too (desktop/src/main/self-hosting/plan-installs.ts), so the user has one.
INSTALL = (
    "curl -fsSL https://chatgpt.com/codex/install.sh | sh -s -- --release"
    f" {codex_program.KNOWN_GOOD}"
)
# Codex's sign-in with no browser on that computer: it prints a page and a code to enter there,
# from any computer.
SIGN_IN = "codex login --device-auth"
NOT_INSTALLED = (
    "Atlas can't use your ChatGPT subscription: Codex isn't on this computer. Install it"
    f" (`{INSTALL}`) and run `codex login` once to sign in, or choose another"
    " in Settings › Model."
)

# What the sign-in check found of the user's own Codex (`check`).
type SignIn = Literal["signed-in", "not-installed", "not-signed-in", "api-account", "unreached"]
# What Settings › Model says when the check finds the subscription can't run the user's chats.
SIGN_IN_WORDS: dict[SignIn, str] = {
    "not-installed": (
        f"Atlas can't find Codex on this computer. Install Codex (`{INSTALL}`), run"
        " `codex login` once to sign in with ChatGPT, then try again."
    ),
    "not-signed-in": (
        "Codex isn't signed in. Run `codex login` once on this computer and sign in with ChatGPT,"
        f" then try again. On a server, run `{SIGN_IN}`."
    ),
    "api-account": (
        "Codex here is signed in with an API key, not a ChatGPT plan. Run `codex logout`, then"
        " `codex login` and sign in with ChatGPT, then try again."
    ),
    "unreached": "Atlas couldn't reach Codex to check. Try again in a moment.",
}

logger = logging.getLogger(__name__)

# Where Codex's installers put `codex` when it isn't on the engine's PATH: npm's own folder, the
# user's local one (where the app puts `codex.exe` on a PC), Homebrew and /usr/local.
INSTALL_PLACES = (
    "~/.npm-global/bin/codex",
    "~/.local/bin/codex",
    "~/.local/bin/codex.exe",
    "/opt/homebrew/bin/codex",
    "/usr/local/bin/codex",
)
# Starting Codex and reading its account takes about a second; a slow machine gets far longer.
_WAIT_SECONDS = 30.0


@dataclass(frozen=True)
class Checked:
    """What the check found, and the version of the Codex it found, when it said."""

    found: SignIn
    version: str | None = None


def chosen(database: sqlite3.Connection | None) -> bool:
    """Whether the profile's chats run on the user's ChatGPT subscription: chosen in Settings ›
    Model, or by config.yaml's `model: chatgpt-subscription` (`subscription_choice`)."""
    return subscription_choice.chosen(database) == "chatgpt"


def users_codex() -> Path | None:
    """The user's own Codex program: `codex` on the engine's PATH, else where its installers put
    it; None when it isn't installed. Atlas never bundles one."""
    if found := shutil.which("codex"):
        return Path(found)
    places = (Path(place).expanduser() for place in INSTALL_PLACES)
    return next((place for place in places if place.is_file() and os.access(place, os.X_OK)), None)


def work_folder() -> tempfile.TemporaryDirectory[str]:
    """A fresh folder of the profile's for one Codex: the model entry it reads, and the empty
    folder it works in. Gone once closed."""
    home = paths.codex_dir()
    home.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(prefix="session-", dir=home)


async def check() -> Checked:
    """Whether the user's own Codex can run their chats on a ChatGPT plan: installed, then started
    and asked who it is signed in as. No turn runs; Atlas never reads Codex's login."""
    codex = users_codex()
    if codex is None:
        return Checked("not-installed")
    folder = work_folder()
    try:
        async with (
            asyncio.timeout(_WAIT_SECONDS),
            codex_program.opened(codex, Path(folder.name)) as opened,
        ):
            account, plan, version = opened.account, opened.plan, opened.version
    except OSError:
        return Checked("not-installed")
    except (CodexBroke, TimeoutError) as broke:
        logger.warning("the Codex sign-in check broke: %s", broke)
        return Checked("unreached")
    finally:
        folder.cleanup()
    logger.info("Codex sign-in check: account=%s plan=%s codex=%s", account, plan, version)
    if note := codex_program.version_note(version):
        logger.warning("%s", note)
    match account:
        case "chatgpt":
            return Checked("signed-in", version)
        case "api-key":
            return Checked("api-account", version)
        case "signed-out":
            return Checked("not-signed-in", version)


async def program() -> subscription_choice.Program:
    """Whether the user's own Codex is installed and signed in with ChatGPT, as `check` finds it:
    an API key's sign-in, or a Codex that doesn't answer, is not."""
    match (await check()).found:
        case "signed-in":
            return "signed-in"
        case "not-installed":
            return "missing"
        case _:
            return "signed-out"


async def turns(
    run: "RunContext", offered: frozenset[str], request: Callable[[], "ModelRequest"]
) -> AsyncGenerator[RunEvent]:
    """The run's turn on the user's ChatGPT subscription (`codex_turns`), or one MessageComplete
    saying Codex isn't installed."""
    codex = users_codex()
    if codex is None:
        yield MessageComplete("error", "", NOT_INSTALLED, reason="your_key")
        return
    # Imported here: the turn reads the model transport, which reads this module.
    from atlas.harness.codex_turns import codex_turns

    async with aclosing(codex_turns(run, offered, request, codex)) as events:
        async for event in events:
            yield event


def serves(request: "ModelRequest", database: sqlite3.Connection | None) -> bool:
    """Whether a call beside a run goes to Codex: on the ChatGPT subscription (`chosen(database)`,
    read at each call), unless the plan can't make it (`subscription_choice.plan_answers`)."""
    return chosen(database) and subscription_choice.plan_answers(request)


async def once(request: "ModelRequest", body: dict[str, object]) -> "ModelReply":
    """The call's reply from Codex (`codex_once`), `body` its Responses API call. Raises
    YourKeyNeeded, saying what to install, when Codex isn't installed, and ModelError when Codex
    doesn't answer."""
    codex = users_codex()
    if codex is None:
        raise YourKeyNeeded(NOT_INSTALLED, cause="Codex is not installed")
    # Imported here: a call reads the model transport, which reads this module.
    from atlas.harness import codex_once

    return await codex_once.reply(request, body, codex)
