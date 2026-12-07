"""Forget everything signs the plans' programs out of the accounts signed in for Atlas alone and
deletes their folders; the logins the user's terminal uses stay
(docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md).

Claude's folder whose Claude Code didn't sign out stays, and Forget everything says why it isn't
finished, so running it again signs it out: on a Mac Claude Code keeps the login in the Keychain,
in an entry named for the folder, so deleting the folder alone would leave the account signed in.
Until it signs out, nothing starts Claude Code there (`paths.plan_sign_out_due`). Codex keeps its
whole login in its folder, so its folder goes even when it didn't sign out."""

import asyncio
import logging
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from atlas import paths
from atlas.harness import claude_subscription, codex_subscription
from atlas.harness.subscription_choice import NotSignedOut
from atlas.store.forgetting import Forgetting, Phase, Step
from atlas.store.model_keys import SubscriptionName

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _SignOut:
    """A plan's program, in the user's words, and how it signs out of Atlas's own folder; with
    `login_elsewhere`, it may keep the login outside that folder, so the folder stays until it
    signs out."""

    name: SubscriptionName
    plan: str
    program: str
    sign_out: Callable[[], Awaitable[NotSignedOut | None]]
    login_elsewhere: bool


_SIGN_OUTS = (
    _SignOut("claude", "Claude", "Claude Code", claude_subscription.sign_out_for_atlas, True),
    _SignOut("chatgpt", "ChatGPT", "Codex", codex_subscription.sign_out_for_atlas, False),
)

_WHY: dict[NotSignedOut, str] = {
    "missing": "Atlas can't find {program} on this computer. Install it again.",
    "didnt-start": "{program} wouldn't start. Make sure it is installed and opens.",
    "hung": "{program} didn't finish signing out in time.",
    "failed": "{program}'s sign-out ended in an error.",
}


async def forget(forgetting: Forgetting) -> None:
    kept = False
    for plan in _SIGN_OUTS:
        folder = paths.plan_sign_in_dir(plan.name)
        if not folder.is_dir():
            continue
        why = await plan.sign_out()
        if why is not None and plan.login_elsewhere:
            kept = True
            await asyncio.to_thread(paths.plan_sign_out_due(plan.name).touch)
            said = _WHY[why].format(program=plan.program)
            forgetting.not_finished.append(
                f"{plan.program} didn't sign out of the {plan.plan} account you signed in to for"
                f" Atlas alone, so it may still be signed in: {said}"
            )
            continue
        if why is not None:
            logger.warning(
                "%s didn't sign out (%s); its folder goes all the same", plan.program, why
            )
        kept = not await _deleted(folder, forgetting) or kept
    if not kept:
        await _deleted(paths.plans_dir(), forgetting)


async def _deleted(folder: Path, forgetting: Forgetting) -> bool:
    try:
        await asyncio.to_thread(shutil.rmtree, folder)
    except FileNotFoundError:
        pass
    except OSError as error:
        logger.warning("a plan's folder for Atlas alone wasn't deleted: %s", error)
        forgetting.not_finished.append(
            f"Atlas couldn't delete {folder}, where a plan's account for Atlas alone signed in."
        )
        return False
    return True


FORGETTING = (Step("plan accounts for Atlas alone", Phase.AFTER_EVERY_RUN, forget),)
