"""Forget everything signs the plans' programs out of the accounts signed in for Atlas alone and
deletes their folders; the logins the user's terminal uses stay
(docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md)."""

import asyncio
import shutil

from atlas import paths
from atlas.harness import claude_subscription, codex_subscription
from atlas.store.forgetting import Forgetting, Phase, Step


async def forget(_: Forgetting) -> None:
    if paths.plan_sign_in_dir("claude").is_dir():
        await claude_subscription.sign_out_for_atlas()
    if paths.plan_sign_in_dir("chatgpt").is_dir():
        await codex_subscription.sign_out_for_atlas()
    plans = paths.plan_sign_in_dir("claude").parent
    if plans.exists():
        await asyncio.to_thread(shutil.rmtree, plans)


FORGETTING = (Step("plan accounts for Atlas alone", Phase.AFTER_EVERY_RUN, forget),)
