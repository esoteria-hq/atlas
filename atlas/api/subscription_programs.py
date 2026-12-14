"""Subscription program status and live model discovery for Claude Code and Codex."""

import asyncio
import sqlite3

from atlas.api.contracts.model_key import (
    ModelChoiceView,
    ModelKeyProgramsView,
    PlanAccountView,
    SubscriptionProgramView,
)
from atlas.harness import (
    claude_subscription,
    codex_program,
    codex_subscription,
    model_lists,
    plan_installs,
    plan_updates,
    subscription_choice,
)
from atlas.harness.subscription_choice import Found, PlanAccount
from atlas.model_providers import PROVIDERS


def choice_view(choice: model_lists.ModelChoice) -> ModelChoiceView:
    return ModelChoiceView(
        name=choice.name,
        shown=choice.shown,
        recommended=choice.recommended,
        efforts=list(choice.efforts) if choice.efforts is not None else None,
    )


async def read(database: sqlite3.Connection, *, refresh: bool = False) -> ModelKeyProgramsView:
    """Claude Code and Codex on the engine's computer, each with its sign-in accounts, install
    commands, live model list when signed in, and update availability."""
    own = claude_subscription.signed_in_with(database)
    claude_sign_in = "program" if own == "atlas" else own
    claude_path = claude_subscription.users_claude()
    codex_path = codex_subscription.users_codex()
    (
        (claude, claude_atlas, chatgpt_status, chatgpt_atlas_status),
        (claude_ver, claude_latest, codex_latest),
    ) = await asyncio.gather(
        asyncio.gather(
            claude_subscription.program(claude_sign_in),
            claude_subscription.program("atlas"),
            codex_subscription.program_and_models("program", refresh=refresh),
            codex_subscription.program_and_models("atlas", refresh=refresh),
        ),
        asyncio.gather(
            plan_updates.installed_version("claude", claude_path),
            plan_updates.latest_version("claude", refresh=refresh)
            if claude_path is not None
            else _none(),
            plan_updates.latest_version("chatgpt", refresh=refresh)
            if codex_path is not None
            else _none(),
        ),
    )
    chatgpt, chatgpt_models = chatgpt_status.found, chatgpt_status.models
    chatgpt_atlas, chatgpt_atlas_models = chatgpt_atlas_status.found, chatgpt_atlas_status.models
    codex_ver = await plan_updates.installed_version(
        "chatgpt",
        codex_path,
        reported=chatgpt_status.version or chatgpt_atlas_status.version,
    )

    claude_state = subscription_choice.state(claude)
    claude_live = (
        await claude_subscription.models(
            own if isinstance(claude_atlas, PlanAccount) and own == "atlas" else claude_sign_in,
            refresh=refresh,
        )
        if claude_state == "signed-in" or isinstance(claude_atlas, PlanAccount)
        else ()
    )
    claude_choices = claude_live or _fallback(PROVIDERS["anthropic"].models)

    codex_own = codex_subscription.signed_in_with(database)
    chatgpt_live = (
        chatgpt_atlas_models
        if codex_own == "atlas" and chatgpt_atlas_models
        else chatgpt_models or chatgpt_atlas_models
    )
    chatgpt_choices = chatgpt_live or _fallback(
        tuple(dict.fromkeys([codex_program.model(), *PROVIDERS["openai"].models]))
    )

    on = plan_installs.computer()
    claude_update = (
        plan_updates.update_command("claude", claude_path, on)
        if plan_updates.is_newer(claude_latest, claude_ver)
        else None
    )
    codex_update = (
        plan_updates.update_command("chatgpt", codex_path, on)
        if plan_updates.is_newer(codex_latest, codex_ver)
        else None
    )
    return ModelKeyProgramsView(
        claude=SubscriptionProgramView(
            state=claude_state,
            account=_account(claude),
            atlas=_account(claude_atlas),
            install=plan_installs.install("claude", on),
            sign_in=plan_installs.sign_in("claude", claude_path, on),
            models=[choice.name for choice in claude_choices],
            model_choices=[choice_view(choice) for choice in claude_choices],
            models_listed=bool(claude_live),
            version=claude_ver,
            latest_version=claude_latest if claude_update else None,
            update=claude_update,
        ),
        chatgpt=SubscriptionProgramView(
            state=subscription_choice.state(chatgpt),
            account=_account(chatgpt),
            atlas=_account(chatgpt_atlas),
            install=plan_installs.install("chatgpt", on),
            sign_in=plan_installs.sign_in("chatgpt", codex_path, on),
            models=[choice.name for choice in chatgpt_choices],
            model_choices=[choice_view(choice) for choice in chatgpt_choices],
            models_listed=bool(chatgpt_live),
            version=codex_ver,
            latest_version=codex_latest if codex_update else None,
            update=codex_update,
        ),
    )


async def _none() -> str | None:
    return None


def _fallback(names: tuple[str, ...]) -> tuple[model_lists.ModelChoice, ...]:
    return tuple(
        model_lists.ModelChoice(name, None, index == 0) for index, name in enumerate(names)
    )


def _account(found: Found) -> PlanAccountView | None:
    if not isinstance(found, PlanAccount):
        return None
    return PlanAccountView(email=found.email, plan=found.plan)
