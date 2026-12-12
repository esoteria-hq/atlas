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
    commands, and live model list when signed in."""
    own = claude_subscription.signed_in_with(database)
    claude_sign_in = "program" if own == "atlas" else own
    (
        claude,
        claude_atlas,
        (chatgpt, chatgpt_models),
        (chatgpt_atlas, chatgpt_atlas_models),
    ) = await asyncio.gather(
        claude_subscription.program(claude_sign_in),
        claude_subscription.program("atlas"),
        codex_subscription.program_and_models("program", refresh=refresh),
        codex_subscription.program_and_models("atlas", refresh=refresh),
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
    return ModelKeyProgramsView(
        claude=SubscriptionProgramView(
            state=claude_state,
            account=_account(claude),
            atlas=_account(claude_atlas),
            install=plan_installs.install("claude", on),
            sign_in=plan_installs.sign_in("claude", claude_subscription.users_claude(), on),
            models=[choice.name for choice in claude_choices],
            model_choices=[choice_view(choice) for choice in claude_choices],
            models_listed=bool(claude_live),
        ),
        chatgpt=SubscriptionProgramView(
            state=subscription_choice.state(chatgpt),
            account=_account(chatgpt),
            atlas=_account(chatgpt_atlas),
            install=plan_installs.install("chatgpt", on),
            sign_in=plan_installs.sign_in("chatgpt", codex_subscription.users_codex(), on),
            models=[choice.name for choice in chatgpt_choices],
            model_choices=[choice_view(choice) for choice in chatgpt_choices],
            models_listed=bool(chatgpt_live),
        ),
    )


def _fallback(names: tuple[str, ...]) -> tuple[model_lists.ModelChoice, ...]:
    return tuple(
        model_lists.ModelChoice(name, None, index == 0) for index, name in enumerate(names)
    )


def _account(found: Found) -> PlanAccountView | None:
    if not isinstance(found, PlanAccount):
        return None
    return PlanAccountView(email=found.email, plan=found.plan)
