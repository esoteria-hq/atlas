"""Forget everything signs the plans' programs out of the accounts signed in for Atlas alone and
deletes their folders; the logins the user's terminal uses stay
(docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md).

A folder whose program didn't sign out stays, and Forget everything says it isn't finished, so
running it again signs it out: on a Mac Claude Code keeps the login in the Keychain, in an entry
named for the folder, so deleting the folder alone would leave the account signed in."""

import asyncio
import logging
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path

from atlas import paths
from atlas.harness import claude_subscription, codex_subscription
from atlas.store.forgetting import Forgetting, Phase, Step
from atlas.store.model_keys import SubscriptionName

logger = logging.getLogger(__name__)

_SIGN_OUTS: tuple[tuple[SubscriptionName, str, str, Callable[[], Awaitable[bool]]], ...] = (
    ("claude", "Claude", "Claude Code", claude_subscription.sign_out_for_atlas),
    ("chatgpt", "ChatGPT", "Codex", codex_subscription.sign_out_for_atlas),
)


async def forget(forgetting: Forgetting) -> None:
    kept = False
    for name, plan, program, sign_out in _SIGN_OUTS:
        folder = paths.plan_sign_in_dir(name)
        if not folder.is_dir():
            continue
        if await sign_out():
            await _delete(folder, forgetting)
            continue
        kept = True
        forgetting.not_finished.append(
            f"{program} didn't sign out of the {plan} account you signed in to for Atlas alone,"
            f" so it may still be signed in. Make sure {program} is installed."
        )
    if not kept:
        await _delete(paths.plans_dir(), forgetting)


async def _delete(folder: Path, forgetting: Forgetting) -> None:
    try:
        await asyncio.to_thread(shutil.rmtree, folder)
    except FileNotFoundError:
        pass
    except OSError as error:
        logger.warning("a plan's folder for Atlas alone wasn't deleted: %s", error)
        forgetting.not_finished.append(
            f"it couldn't delete {folder}, where a plan's account for Atlas alone signed in."
        )


FORGETTING = (Step("plan accounts for Atlas alone", Phase.AFTER_EVERY_RUN, forget),)
