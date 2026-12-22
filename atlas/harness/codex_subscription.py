"""Whether the profile runs on the user's own ChatGPT subscription (chosen in Settings › Language,
`model_keys.subscription`, or by config.yaml's `model: chatgpt-subscription`), where the user's own
Codex is, whether it is signed in with ChatGPT (`check`, as Settings chooses it, and `program`, for
an app on another computer), a run's turn and a call beside it there when Codex is installed, and
what Atlas says when it isn't
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md,
docs/adr/2026-12-05-a-plan-for-atlas-on-another-computer-is-set-up-there.md)."""

import asyncio
import logging
import sqlite3
import tempfile
import time
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from atlas import config, paths
from atlas.harness import codex_program, model_lists, subscription_choice
from atlas.harness.codex_app_server import CodexBroke
from atlas.harness.events import MessageComplete, RunEvent
from atlas.harness.model_errors import YourKeyNeeded
from atlas.harness.subscription_choice import Found, NotSignedOut, PlanAccount
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.model_keys import SignInFolder

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext
    from atlas.harness.openai_transport import ModelReply, ModelRequest
    from atlas.harness.side_workers import SideCallPool

NEEDS_A_KEY = subscription_choice.NEEDS_A_KEY["chatgpt"]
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
    " in Settings › Language."
)
# Signing in with `codex login` would sign in the user's terminal, not Atlas's own folder.
ATLAS_NOT_INSTALLED = (
    "Atlas can't use the ChatGPT account you signed in to for Atlas alone: Codex isn't on this"
    f" computer. Install it again (`{INSTALL}`), then in Settings › Language choose Use a different"
    " account and sign in."
)

type SignIn = Literal[
    "signed-in",
    "not-installed",
    "atlas-not-installed",
    "not-signed-in",
    "atlas-signed-out",
    "api-account",
    "atlas-api-account",
    "unreached",
]
SIGN_IN_WORDS: dict[SignIn, str] = {
    "not-installed": (
        f"Atlas can't find Codex on this computer. Install Codex (`{INSTALL}`), run"
        " `codex login` once to sign in with ChatGPT, then try again."
    ),
    "not-signed-in": (
        "Codex isn't signed in. Run `codex login` once on this computer and sign in with ChatGPT,"
        f" then try again. On a server, run `{SIGN_IN}`."
    ),
    "atlas-not-installed": ATLAS_NOT_INSTALLED,
    "atlas-signed-out": subscription_choice.ATLAS_SIGNED_OUT["chatgpt"],
    "api-account": (
        "Codex here is signed in with an API key, not a ChatGPT plan. Run `codex logout`, then"
        " `codex login` and sign in with ChatGPT, then try again."
    ),
    "atlas-api-account": subscription_choice.ATLAS_ON_AN_API_KEY["chatgpt"],
    "unreached": "Atlas couldn't reach Codex to check. Try again in a moment.",
}

logger = logging.getLogger(__name__)

INSTALL_PLACES = (
    "~/.npm-global/bin/codex",
    "~/.local/bin/codex",
    "~/.local/bin/codex.exe",
    "/opt/homebrew/bin/codex",
    "/usr/local/bin/codex",
)
_WAIT_SECONDS = 30.0
_MODELS_TTL_SECONDS = 600.0
_models_cache: dict[SignInFolder, tuple[float, tuple[model_lists.ModelChoice, ...]]] = {}


# ChatGPT's plans, by Codex's `planType`, whose Codex has no picture tool
# (docs/adr/2026-12-22-a-chatgpt-plan-makes-its-own-pictures.md).
PLANS_WITHOUT_PICTURES = frozenset({"free"})
# The plan each sign-in was last found on, and when.
_plans_found: dict[SignInFolder, tuple[float, str | None]] = {}


def clear_models_cache() -> None:
    _models_cache.clear()
    _plans_found.clear()


def found_on(sign_in: SignInFolder, plan: str | None) -> None:
    """Remember the `plan` Codex names for `sign_in` (`makes_pictures`)."""
    _plans_found[sign_in] = (time.monotonic(), plan)  # real clock: how fresh the plan is


@dataclass(frozen=True)
class Checked:
    """What the check found, the version of the Codex it found, when it said, once signed in
    the account and plan it names, and the live models Codex listed for that sign-in."""

    found: SignIn
    version: str | None = None
    account: PlanAccount | None = None
    models: tuple[model_lists.ModelChoice, ...] = ()


def chosen(database: sqlite3.Connection | None) -> bool:
    """Whether the profile's chats run on the user's ChatGPT subscription: chosen in Settings ›
    Model, or by config.yaml's `model: chatgpt-subscription` (`subscription_choice`)."""
    return subscription_choice.chosen(database) == "chatgpt"


def may_make_pictures(database: sqlite3.Connection | None) -> bool:
    """Whether pictures may go to the user's ChatGPT plan: the chats run on it, on an Atlas of the
    user's own, since OpenAI never allows Codex's own sign-in in a hosted service."""
    return config.self_hosted() and chosen(database)


async def makes_pictures(database: sqlite3.Connection | None) -> bool:
    """Whether the user's ChatGPT plan makes their pictures where no image model is set up, as far
    as Codex last said: on a plan with the picture tool, or one it doesn't name. Codex is asked at
    most every ten minutes."""
    if not may_make_pictures(database):
        return False
    sign_in = signed_in_with(database)
    found = _plans_found.get(sign_in)
    now = time.monotonic()  # real clock: how fresh the plan is
    if found is None or now - found[0] >= _MODELS_TTL_SECONDS:
        _plans_found[sign_in] = (now, None)
        await check(sign_in)
        found = _plans_found[sign_in]
    return found[1] not in PLANS_WITHOUT_PICTURES


def signed_in_with(database: sqlite3.Connection | None) -> SignInFolder:
    """The folder Codex signs in from for the ChatGPT subscription (primary or backup): Atlas's own,
    or Codex's own, as with config.yaml's line and no choice made."""
    chosen = waterfall_store.subscription_for(database, "chatgpt") if database is not None else None
    on_atlas = chosen is not None and chosen.sign_in == "atlas"
    return "atlas" if on_atlas else "program"


def not_installed(sign_in: SignInFolder) -> str:
    """What the user reads when Codex isn't installed, signing in from the folder `sign_in`
    names: for Atlas's own, to sign in again from Settings, never with `codex login`."""
    return ATLAS_NOT_INSTALLED if sign_in == "atlas" else NOT_INSTALLED


def users_codex() -> Path | None:
    """The user's own Codex program: `codex` on the engine's PATH, else where its installers put
    it; None when it isn't installed. Atlas never bundles one."""
    return paths.users_program("codex", INSTALL_PLACES)


def work_folder() -> tempfile.TemporaryDirectory[str]:
    """A fresh folder of the profile's for one Codex: the model entry it reads, and the empty folder
    it works in. Gone once closed."""
    home = paths.codex_dir()
    home.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(prefix="session-", dir=home)


async def check(sign_in: SignInFolder) -> Checked:
    """Whether the user's own Codex can run their chats on a ChatGPT plan, signed in from the
    folder `sign_in` names: installed, then started and asked who it is signed in as. No turn
    runs; Atlas never reads Codex's login, only what Codex says of it. The email is never
    logged."""
    codex = users_codex()
    if codex is None:
        return Checked("atlas-not-installed" if sign_in == "atlas" else "not-installed")
    if subscription_choice.atlas_folder_gone("chatgpt", sign_in):
        return Checked("atlas-signed-out")
    folder = work_folder()
    try:
        async with (
            asyncio.timeout(_WAIT_SECONDS),
            codex_program.opened_catalog(codex, Path(folder.name), sign_in) as opened,
        ):
            account, plan, version = opened.account, opened.plan, opened.version
            email = opened.email
            listed = opened.models
    except OSError:
        return Checked("atlas-not-installed" if sign_in == "atlas" else "not-installed")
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
            found_on(sign_in, plan)
            named = PlanAccount(email, codex_program.plan_words(plan))
            chosen_models = listed or codex_program.cached_models(sign_in)
            if chosen_models:
                _models_cache[sign_in] = (
                    time.monotonic(),  # real clock: cache expiry for Codex model list
                    chosen_models,
                )
            return Checked("signed-in", version, named, chosen_models)
        case "api-key" if sign_in == "atlas":
            return Checked("atlas-api-account", version)
        case "api-key":
            return Checked("api-account", version)
        case "signed-out" if sign_in == "atlas":
            return Checked("atlas-signed-out", version)
        case "signed-out":
            return Checked("not-signed-in", version)


async def sign_out_for_atlas() -> NotSignedOut | None:
    """Why Codex didn't sign out of Atlas's own folder, as Forget everything has it do; None when
    it did. The login the user's terminal uses stays."""
    return await subscription_choice.sign_out(
        users_codex(), ["logout"], codex_program.environment("atlas")
    )


async def program(sign_in: SignInFolder) -> Found:
    """Whether the user's own Codex is installed and signed in with ChatGPT from the folder
    `sign_in` names, and as whom, as `check` finds it: an API key's sign-in, or a Codex that
    doesn't answer, is not. Atlas's own folder not made yet is signed out, with nothing
    started."""
    checked = await check(sign_in)
    return _found_of(checked)


@dataclass(frozen=True)
class ProgramModels:
    """Sign-in account, live model choices, and Codex version from one Codex check."""

    found: Found
    models: tuple[model_lists.ModelChoice, ...]
    version: str | None = None


async def program_and_models(sign_in: SignInFolder, *, refresh: bool = False) -> ProgramModels:
    """Sign-in state, live models, and version from a single Codex check; uses the cached list when
    valid unless `refresh` is True."""
    checked = await check(sign_in)
    found = _found_of(checked)
    if checked.models:
        return ProgramModels(found, checked.models, checked.version)
    if not refresh:
        cached = _models_cache.get(sign_in)
        now = time.monotonic()  # real clock: cache expiry for Codex model list
        if cached is not None and now - cached[0] < _MODELS_TTL_SECONDS:
            return ProgramModels(found, cached[1], checked.version)
    models = codex_program.cached_models(sign_in) if isinstance(found, PlanAccount) else ()
    return ProgramModels(found, models, checked.version)


def _found_of(checked: Checked) -> Found:
    match checked.found:
        case "signed-in" if checked.account is not None:
            return checked.account
        case "not-installed" | "atlas-not-installed":
            return "missing"
        case _:
            return "signed-out"


async def turns(
    run: "RunContext",
    offered: frozenset[str],
    request: Callable[[], "ModelRequest"],
    *,
    allow_failover: bool = False,
) -> AsyncGenerator[RunEvent]:
    """The run's turn on the user's ChatGPT subscription (`codex_turns`), or one MessageComplete
    saying Codex isn't installed."""
    codex = users_codex()
    if codex is None:
        said = not_installed(signed_in_with(run.connection))
        yield MessageComplete("error", "", said, reason="your_key")
        return
    from atlas.harness.codex_turns import codex_turns

    async with aclosing(
        codex_turns(run, offered, request, codex, allow_failover=allow_failover)
    ) as events:
        async for event in events:
            yield event


def serves(request: "ModelRequest", database: sqlite3.Connection | None) -> bool:
    """Whether a call beside a run goes to Codex: on the ChatGPT subscription (`chosen(database)`,
    read at each call), including picture vision calls."""
    return chosen(database) and subscription_choice.plan_answers(request, allows_picture=True)


async def once(
    request: "ModelRequest",
    body: dict[str, object],
    database: sqlite3.Connection | None,
    *,
    side_pool: "SideCallPool | None" = None,
    model_override: str | None = None,
) -> "ModelReply":
    """The call's reply from Codex (`codex_once`), `body` its Responses API call, signed in from
    the folder `database`'s Settings chose. Raises YourKeyNeeded, saying what to install, when
    Codex isn't installed, and ModelError when Codex doesn't answer."""
    sign_in = signed_in_with(database)
    codex = users_codex()
    if codex is None:
        raise YourKeyNeeded(not_installed(sign_in), cause="Codex is not installed")
    from atlas.harness import codex_once

    chosen_sub = (
        waterfall_store.subscription_for(database, "chatgpt") if database is not None else None
    )
    chosen_model = model_override or (chosen_sub.model if chosen_sub else None)
    return await codex_once.reply_to(
        request,
        body,
        codex_once.CodexTarget(codex, sign_in, chosen_model=chosen_model, side_pool=side_pool),
    )
