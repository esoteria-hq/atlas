"""Settings › Language over /ws (ws.HANDLERS takes them from MODEL_KEY_ANSWERS): the user's own
model key, read, checked with its provider and kept, or removed (`store.model_keys`,
`harness.own_model`); and a subscription of the user's for their chats, chosen once their own
Claude Code is checked signed in to a Claude plan (`harness.claude_subscription`) or their own
Codex signed in with ChatGPT (`harness.codex_subscription`), or left; and whether each program is
on the engine's computer, for an app on another one. A key or a sign-in token
comes in only on the user's own save and never goes out; nothing here logs one."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from pydantic import SecretStr

from atlas.api import data_recipients
from atlas.api.contracts.model_key import (
    BackgroundModelView,
    LocalModelServerView,
    ModelChoiceView,
    ModelKeyGetParams,
    ModelKeyLeaveSubscriptionParams,
    ModelKeyLocalServersParams,
    ModelKeyLocalServersView,
    ModelKeyModelsParams,
    ModelKeyProgramsParams,
    ModelKeyProgramsView,
    ModelKeyRemoveParams,
    ModelKeySaveParams,
    ModelKeySaveSubagentParams,
    ModelKeySetEffortParams,
    ModelKeyTestParams,
    ModelKeyTestView,
    ModelKeyUseSubscriptionParams,
    ModelKeyView,
    ModelListView,
    ModelProviderName,
    ModelProviderView,
    ModelUse,
    PlanAccountView,
    SubagentInheritView,
    SubagentModelView,
    SubagentProviderView,
    SubagentSubscriptionView,
    SubscriptionProgramView,
    SubscriptionView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.harness import (
    claude_subscription,
    codex_program,
    codex_subscription,
    model_lists,
    model_server,
    model_tries,
    own_model,
    plan_installs,
    subscription_choice,
)
from atlas.harness.model_server import ServerUnfit, ServerUnreached
from atlas.harness.model_tries import ModelCantRun, ModelUnfit, ModelUnreached
from atlas.harness.subscription_choice import Found, PlanAccount
from atlas.model_providers import (
    PROVIDERS,
    AddressRefused,
    ServerAddress,
    ServerModel,
    provider,
    server_address,
)
from atlas.store import model_holds, model_keys, tried_models
from atlas.store.model_keys import KeyRefused
from atlas.store.vault import VaultUnavailable

if TYPE_CHECKING:
    import sqlite3

    from atlas.api.ws import RpcConnection
    from atlas.model_providers import Provider
    from atlas.store.model_keys import SubscriptionName


async def get(connection: RpcConnection, _: ModelKeyGetParams) -> ModelKeyView:
    return view(connection)


async def models(connection: RpcConnection, params: ModelKeyModelsParams) -> ModelListView:
    """The models to choose from for the provider named, read with the key typed, else the one
    saved for it (a model server's only at the same address), else Atlas's suggestions."""
    chosen = PROVIDERS[params.provider]
    if not model_keys.takes(chosen):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, model_keys.RUN_IT_YOURSELF)
    key = params.key
    if key is None:
        try:
            key = model_keys.kept(connection.database, chosen.name, params.address)
        except KeyRefused:
            key = None
        except VaultUnavailable as error:
            raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    address: ServerAddress | None = None
    if chosen.base_url is None:
        try:
            address = server_address(params.address or "")
        except AddressRefused:
            return _list_view(model_lists.suggested(chosen))
    tried = tried_models.outcomes(connection.database, chosen.name)
    return _list_view(await model_lists.offered(chosen, key, address, tried))


def _list_view(offered: model_lists.ModelList) -> ModelListView:
    return ModelListView(
        models=[
            ModelChoiceView(name=each.name, shown=each.shown, recommended=each.recommended)
            for each in offered.models
        ],
        listed=offered.listed,
    )


def _kept_or_keyless(
    database: sqlite3.Connection,
    provider_name: ModelProviderName,
    address: str | None,
    *,
    slot: Literal["primary", "background", "subagent"],
) -> SecretStr:
    try:
        return model_keys.kept(
            database,
            provider_name,
            address,
            background=slot == "background",
            subagent=slot == "subagent",
        )
    except KeyRefused:
        chosen = provider(provider_name) if slot == "subagent" else None
        if chosen is not None and chosen.base_url is None and model_keys.takes(chosen):
            sub, own = model_keys.saved_subagent(database), model_keys.saved(database)
            saved_sub = sub is not None and sub.mode == "provider" and sub.provider == provider_name
            if not saved_sub and not (own is not None and own.provider == provider_name):
                return SecretStr("")
        raise


@dataclass(frozen=True)
class _SaveTarget:
    provider: ModelProviderName
    model: str
    typed: SecretStr | None
    address: str | None


async def _validated_save(
    connection: RpcConnection,
    target: _SaveTarget,
    *,
    slot: Literal["primary", "background", "subagent"] = "primary",
) -> tuple[Provider, str, SecretStr, ServerModel | None]:
    typed = target.typed
    try:
        if typed is None:
            typed = _kept_or_keyless(
                connection.database, target.provider, target.address, slot=slot
            )
        chosen, model, key = model_keys.checked(target.provider, target.model, typed)
    except KeyRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    server: ServerModel | None = None
    if chosen.base_url is None:
        server = await _checked_server(target.address or "", model, key)
    elif target.address is not None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"{chosen.shown} takes no address: Atlas knows where it is.",
        )
    else:
        await _checked_key(chosen, key)
        await _tried(connection, chosen, model, key)
    return chosen, model, key, server


async def save(connection: RpcConnection, params: ModelKeySaveParams) -> ModelKeyView:
    """Check the key with its provider and try the model with one small call
    (`model_tries.try_model`), then keep them; with no key, the one saved before
    (`model_keys.kept`), checked again. The check was a call that worked, so work
    held for want of a key goes on at once (`_works`): a chat whose title call was refused
    meanwhile is named as its run carries on (`Titler.chat_goes_on`), and a routine's description
    comes on its loop's next pass (`routine_descriptions`), as after a used-up Model allowance is
    lifted."""
    chosen, model, key, server = await _validated_save(
        connection,
        _SaveTarget(params.provider, params.model, params.key, params.address),
        slot="primary",
    )
    try:
        model_keys.save(
            connection.database,
            chosen.name,
            model,
            key,
            now=connection.accounts.clock().timestamp(),
            server=server,
            keep_subscription=params.keep_subscription,
        )
    except KeyRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    _works(connection)
    return view(connection)


async def save_background(connection: RpcConnection, params: ModelKeySaveParams) -> ModelKeyView:
    """Check and save a dedicated model for background runs without changing the primary model
    or active subscription."""
    chosen, model, key, server = await _validated_save(
        connection,
        _SaveTarget(params.provider, params.model, params.key, params.address),
        slot="background",
    )
    try:
        model_keys.save_background(
            connection.database,
            chosen.name,
            model,
            key,
            now=connection.accounts.clock().timestamp(),
            server=server,
        )
    except KeyRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    return view(connection)


async def remove_background(connection: RpcConnection, _: ModelKeyRemoveParams) -> ModelKeyView:
    model_keys.remove_background(connection.database)
    return view(connection)


async def save_subagent(
    connection: RpcConnection, params: ModelKeySaveSubagentParams
) -> ModelKeyView:
    """Check and save a dedicated model for interactive subagents: either a model on the active
    Claude or ChatGPT subscription, or an API provider or local model server."""
    if params.mode == "subscription":
        on = subscription_choice.chosen(connection.database)
        if on is None:
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                "Connect a Claude or ChatGPT subscription first, or choose an API provider for"
                " subagents.",
            )
        if params.subscription is not None and params.subscription != on:
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                f"Subagents can only use your active {on} subscription.",
            )
        try:
            model_keys.save_subagent_subscription(
                connection.database,
                on,
                params.model,
                effort=params.effort,
                now=connection.accounts.clock().timestamp(),
            )
        except KeyRefused as error:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
        return view(connection)

    if params.provider is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Choose a provider for subagents.")
    chosen, model, key, server = await _validated_save(
        connection,
        _SaveTarget(params.provider, params.model, params.key, params.address),
        slot="subagent",
    )
    try:
        model_keys.save_subagent_provider(
            connection.database,
            model_keys.SubagentProviderSpec(
                chosen.name, model, key, effort=params.effort, server=server
            ),
            now=connection.accounts.clock().timestamp(),
        )
    except KeyRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    return view(connection)


async def remove_subagent(connection: RpcConnection, _: ModelKeyRemoveParams) -> ModelKeyView:
    model_keys.remove_subagent(connection.database)
    return view(connection)


async def set_effort(connection: RpcConnection, params: ModelKeySetEffortParams) -> ModelKeyView:
    try:
        model_keys.set_effort(
            connection.database,
            params.effort,
            now=connection.accounts.clock().timestamp(),
        )
    except KeyRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    return view(connection)


async def _checked_key(chosen: Provider, key: SecretStr) -> None:
    match await own_model.check_key(chosen, key):
        case "refused":
            raise RpcError(RpcErrorCode.INVALID_PARAMS, _refused(chosen))
        case "unreached":
            raise RpcError(RpcErrorCode.UNAVAILABLE, _unreached(chosen))
        case "works":
            pass


def _refused(chosen: Provider) -> str:
    return (
        f"{chosen.shown} refused that key. Check you copied all of it, or make a new one at"
        f" {chosen.keys_page}."
    )


def _unreached(chosen: Provider) -> str:
    return f"Atlas couldn't reach {chosen.shown} to check the key. Try again in a moment."


async def test(connection: RpcConnection, params: ModelKeyTestParams) -> ModelKeyTestView:
    """What the provider says of the key typed, else the one saved for it, in Save's free read;
    for the user's own model server, its check again at the saved address with the saved model.
    Keeps and changes nothing."""
    chosen = PROVIDERS[params.provider]
    if not model_keys.takes(chosen):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, model_keys.RUN_IT_YOURSELF)
    if chosen.base_url is None:
        return await _tested_server(connection)
    key = params.key
    if key is None:
        try:
            key = model_keys.kept(connection.database, chosen.name, None)
        except KeyRefused:
            return ModelKeyTestView(works=False, said=f"Paste your {chosen.shown} key to test it.")
        except VaultUnavailable as error:
            raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    match await own_model.check_key(chosen, SecretStr(key.get_secret_value().strip())):
        case "works":
            return ModelKeyTestView(works=True, said=f"{chosen.shown} took your key.")
        case "refused":
            return ModelKeyTestView(works=False, said=_refused(chosen))
        case "unreached":
            return ModelKeyTestView(works=False, said=_unreached(chosen))


async def _tested_server(connection: RpcConnection) -> ModelKeyTestView:
    own = model_keys.saved(connection.database)
    if own is None or own.server is None:
        return ModelKeyTestView(
            works=False, said="Set up your model server first: its address and a model."
        )
    try:
        key = model_keys.kept(connection.database, own.provider, own.server.address)
        await model_server.check(server_address(own.server.address), own.model, key)
    except (KeyRefused, AddressRefused, ServerUnfit, ServerUnreached) as error:
        return ModelKeyTestView(works=False, said=str(error))
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    return ModelKeyTestView(works=True, said=f"Your model server answered with {own.model}.")


async def _tried(connection: RpcConnection, chosen: Provider, model: str, key: SecretStr) -> None:
    """Raises RpcError, in the user's words, unless `model` takes a small call with a tool. What
    the try found of the model itself is kept for the list (`tried_models`)."""
    now = connection.accounts.clock().timestamp()
    chosen_effort = model_keys.effort(connection.database)
    try:
        if chosen_effort is not None:
            await model_tries.try_model(chosen, model, key, effort=chosen_effort)
        else:
            await model_tries.try_model(chosen, model, key)
    except ModelCantRun as error:
        tried_models.remember(connection.database, chosen.name, model, runs=False, now=now)
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    except ModelUnfit as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    except ModelUnreached as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from None
    tried_models.remember(connection.database, chosen.name, model, runs=True, now=now)


async def _checked_server(typed: str, model: str, key: SecretStr) -> ServerModel:
    try:
        return await model_server.check(server_address(typed), model, key)
    except (AddressRefused, ServerUnfit) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    except ServerUnreached as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from None


async def remove(connection: RpcConnection, _: ModelKeyRemoveParams) -> ModelKeyView:
    model_keys.remove(connection.database)
    return view(connection)


async def use_subscription(
    connection: RpcConnection, params: ModelKeyUseSubscriptionParams
) -> ModelKeyView:
    """Check the subscription named, then run the user's chats on it in place of any other, and let
    work held for want of a key go on at once (`_works`). A key saved stays, for the work the
    subscription doesn't run yet."""
    if params.name == "chatgpt":
        return await _use_chatgpt(connection, params)
    return await _use_claude(connection, params)


async def _use_claude(
    connection: RpcConnection, params: ModelKeyUseSubscriptionParams
) -> ModelKeyView:
    database = connection.database
    try:
        token = model_keys.checked_sign_in(params.token, params.sign_in)
        chosen_model = model_keys.checked_model(params.model)
    except KeyRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    if params.sign_in == "atlas":
        subscription_choice.signed_in_again("claude")
    sign_in = token or params.sign_in or claude_subscription.signed_in_with(database)
    match await claude_subscription.check(sign_in):
        case "signed-in":
            pass
        case "unreached" as found:
            raise RpcError(RpcErrorCode.UNAVAILABLE, claude_subscription.SIGN_IN_WORDS[found])
        case found:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, claude_subscription.SIGN_IN_WORDS[found])
    try:
        model_keys.choose_subscription(
            database,
            "claude",
            token,
            sign_in=params.sign_in,
            model=chosen_model,
            now=connection.accounts.clock().timestamp(),
        )
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    _works(connection)
    return view(connection)


async def _use_chatgpt(
    connection: RpcConnection, params: ModelKeyUseSubscriptionParams
) -> ModelKeyView:
    if params.token is not None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Only a Claude subscription takes a token.")
    try:
        chosen_model = model_keys.checked_model(params.model)
    except KeyRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    if params.sign_in == "atlas":
        subscription_choice.signed_in_again("chatgpt")
    sign_in = params.sign_in or codex_subscription.signed_in_with(connection.database)
    checked = await codex_subscription.check(sign_in)
    match checked.found:
        case "signed-in":
            pass
        case "unreached" as found:
            raise RpcError(RpcErrorCode.UNAVAILABLE, codex_subscription.SIGN_IN_WORDS[found])
        case found:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, codex_subscription.SIGN_IN_WORDS[found])
    model_keys.choose_subscription(
        connection.database,
        "chatgpt",
        sign_in=sign_in,
        version=checked.version,
        model=chosen_model,
        now=connection.accounts.clock().timestamp(),
    )
    _works(connection)
    return view(connection)


def _works(connection: RpcConnection) -> None:
    model_holds.works(
        connection.database,
        now=connection.accounts.clock().timestamp(),
        release_plan_limit=True,
    )


async def leave_subscription(
    connection: RpcConnection, _: ModelKeyLeaveSubscriptionParams
) -> ModelKeyView:
    model_keys.leave_subscription(connection.database)
    _works(connection)
    return view(connection)


async def programs(connection: RpcConnection, _: ModelKeyProgramsParams) -> ModelKeyProgramsView:
    """Claude Code and Codex on the engine's computer, each as it says itself, from its own
    sign-in (Claude Code's with the token the user pasted, when the subscription signs in with
    one) and from the one it keeps for Atlas alone, and as whom; and the commands that install and
    sign in each there, in its own shell (`plan_installs`,
    docs/adr/2026-12-05-a-plan-for-atlas-on-another-computer-is-set-up-there.md,
    docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md)."""
    own = claude_subscription.signed_in_with(connection.database)
    claude, claude_atlas, chatgpt, chatgpt_atlas = await asyncio.gather(
        claude_subscription.program("program" if own == "atlas" else own),
        claude_subscription.program("atlas"),
        codex_subscription.program("program"),
        codex_subscription.program("atlas"),
    )
    on = plan_installs.computer()
    return ModelKeyProgramsView(
        claude=SubscriptionProgramView(
            state=subscription_choice.state(claude),
            account=_account(claude),
            atlas=_account(claude_atlas),
            install=plan_installs.install("claude", on),
            sign_in=plan_installs.sign_in("claude", claude_subscription.users_claude(), on),
            models=list(PROVIDERS["anthropic"].models),
        ),
        chatgpt=SubscriptionProgramView(
            state=subscription_choice.state(chatgpt),
            account=_account(chatgpt),
            atlas=_account(chatgpt_atlas),
            install=plan_installs.install("chatgpt", on),
            sign_in=plan_installs.sign_in("chatgpt", codex_subscription.users_codex(), on),
            models=list(dict.fromkeys([codex_program.model(), *PROVIDERS["openai"].models])),
        ),
    )


def _account(found: Found) -> PlanAccountView | None:
    if not isinstance(found, PlanAccount):
        return None
    return PlanAccountView(email=found.email, plan=found.plan)


def view(connection: RpcConnection) -> ModelKeyView:
    database = connection.database
    own, plan = model_keys.saved(database), model_keys.plan(database)
    chosen = provider(own.provider) if own else None
    on = subscription_choice.chosen(database)
    use = _ON[on] if on else model_keys.use(plan, own, atlas_key=connection.agent.atlas_key)
    return ModelKeyView(
        use=use,
        plan=plan,
        provider=own.provider if own else None,
        model=own.model if own else None,
        saved_at=own.saved_at if own else None,
        refused=own_model.refused_words(chosen) if own and chosen and own.refused_at else None,
        address=own.server.address if own and own.server else None,
        notes=model_server.notes(own.model, own.server) if own and own.server else [],
        providers=[
            ModelProviderView(
                name=each.name,
                shown=each.shown,
                models=list(each.models),
                keys_page=each.keys_page,
                free_tier=each.free_tier,
            )
            for each in PROVIDERS.values()
            if model_keys.takes(each)
        ],
        subscription=_subscription(database),
        background=_background(database),
        subagent=_subagent(database),
        effort=model_keys.effort(database) or model_keys.default_effort(),
        recipients=data_recipients.recipients(
            database, on=on, atlas_key=connection.agent.atlas_key
        ),
    )


def _background(database: sqlite3.Connection) -> BackgroundModelView | None:
    bg = model_keys.saved_background(database)
    if bg is None:
        return None
    chosen = provider(bg.provider)
    return BackgroundModelView(
        provider=bg.provider,
        model=bg.model,
        saved_at=bg.saved_at,
        refused=own_model.refused_words(chosen) if chosen and bg.refused_at else None,
        address=bg.server.address if bg.server else None,
        notes=model_server.notes(bg.model, bg.server) if bg.server else [],
    )


def _subagent(database: sqlite3.Connection) -> SubagentModelView:
    sub = model_keys.saved_subagent(database)
    if sub is None:
        return SubagentInheritView()
    if sub.mode == "subscription":
        return SubagentSubscriptionView(
            subscription=sub.subscription,
            model=sub.model,
            saved_at=sub.saved_at,
            effort=sub.effort or "low",
        )
    chosen = provider(sub.provider)
    return SubagentProviderView(
        provider=sub.provider,
        model=sub.model,
        saved_at=sub.saved_at,
        refused=own_model.refused_words(chosen) if chosen and sub.refused_at else None,
        address=sub.server.address if sub.server else None,
        notes=model_server.notes(sub.model, sub.server) if sub.server else [],
        effort=sub.effort or "low",
    )


_ON: dict[SubscriptionName, ModelUse] = {
    "claude": "claude-subscription",
    "chatgpt": "chatgpt-subscription",
}


def _subscription(database: sqlite3.Connection) -> SubscriptionView | None:
    on, in_config = subscription_choice.chosen(database), subscription_choice.in_config()
    if on is None:
        return None
    chosen = model_keys.subscription(database)
    if chosen is not None and chosen.name != on:
        chosen = None
    return SubscriptionView(
        name=on,
        since=chosen.chosen_at if chosen else None,
        sign_in=chosen.sign_in if chosen else "program",
        in_config=in_config is not None,
        note=codex_program.version_note(chosen.version) if chosen else None,
        model=chosen.model if chosen else None,
    )


async def local_servers(
    _: RpcConnection, __: ModelKeyLocalServersParams
) -> ModelKeyLocalServersView:
    found = await model_server.detect_local()
    return ModelKeyLocalServersView(
        servers=[
            LocalModelServerView(
                name=each.name,
                address=each.address,
                models=list(each.models),
                needs_key=each.needs_key,
            )
            for each in found
        ]
    )


MODEL_KEY_ANSWERS = (
    rpc(
        "model_key.get",
        get,
        (
            "Whose key the profile's model calls go out on, the saved key's provider and model,"
            " and the providers a key can be brought to. Never the key."
        ),
    ),
    rpc(
        "model_key.models",
        models,
        (
            "The models a provider serves to the key that are chat models calling tools, newest"
            " first, Atlas's recommended one marked, read from the provider's own model list"
            " with the key typed or the one saved; Atlas's suggestions when there is no key or"
            " the list can't be read. Refused (invalid params) for a provider this Atlas takes"
            " no key for. Keeps nothing."
        ),
    ),
    rpc(
        "model_key.save",
        save,
        (
            "Check the user's key with its provider in one free read and try the model with one"
            " small call that offers it a tool, then keep the key, sealed, for every later"
            " model call; a null key keeps the one saved for the same provider (and a model"
            " server's at the same address), checked again with the new model. Refused (invalid"
            " params) when the provider refuses the key, has no such model or won't run it, the"
            " model can't call tools, or there is no key to keep; unavailable when the provider"
            " can't be asked or the Vault can't be opened. Nothing is kept unless it works."
        ),
    ),
    rpc(
        "model_key.test",
        test,
        (
            "Ask the provider about the key typed, or the one saved for it, in the same free"
            " read Save makes, and say in a sentence whether it works; for the user's own model"
            " server, check it again at its address with its model. Keeps and changes nothing."
        ),
    ),
    rpc(
        "model_key.remove",
        remove,
        (
            "Forget the user's key: calls go out on Atlas's key again, unless the Plan is the"
            " own-key one."
        ),
    ),
    rpc(
        "model_key.save_background",
        save_background,
        (
            "Check and save a dedicated model for background runs (routines, wake-ups, hourly"
            " rounds, memory upkeep) without changing the primary chat model or active"
            " subscription."
        ),
    ),
    rpc(
        "model_key.remove_background",
        remove_background,
        ("Forget the dedicated background model so background runs use the primary model again."),
    ),
    rpc(
        "model_key.save_subagent",
        save_subagent,
        (
            "Check and save a dedicated model and effort for interactive subagents: either a"
            " model on the active Claude or ChatGPT subscription or any API provider or local"
            " model server, without changing the primary chat model or active subscription."
        ),
    ),
    rpc(
        "model_key.remove_subagent",
        remove_subagent,
        (
            "Forget the dedicated subagent model so interactive subagents use the primary model"
            " again."
        ),
    ),
    rpc(
        "model_key.use_subscription",
        use_subscription,
        (
            "Check the subscription named, then run the user's chats on it in place of any"
            " other: for Claude, that the user's own Claude Code is installed and signed in to"
            " a Claude plan, with one small turn on it (or the pasted token from `claude"
            " setup-token`); for ChatGPT, that their own Codex is installed and signed in with"
            " ChatGPT, asked without a turn. Saving a key, or leaving it, switches them back."
            " Refused (invalid params), in the user's words, when the program is missing,"
            " signed out or on an API key, the token isn't taken, or a token is given for"
            " ChatGPT; unavailable when it can't be reached or the Vault can't be opened."
            " Nothing is kept unless it works."
        ),
    ),
    rpc(
        "model_key.leave_subscription",
        leave_subscription,
        (
            "Stop running the user's chats on their subscription and forget any token: they run"
            " on the saved key again, or Atlas's."
        ),
    ),
    rpc(
        "model_key.set_effort",
        set_effort,
        (
            "Set the reasoning effort used for interactive chats (Low, Medium, High, or Max)"
            " across subscriptions, API keys, and local servers."
        ),
    ),
    rpc(
        "model_key.programs",
        programs,
        (
            "Whether the user's own Claude Code and Codex are installed and signed in to their"
            " plan on the engine's computer, as each program says, with no turn spent; and the"
            " commands that install and sign in each there. For an app on another computer,"
            " whose own programs the engine never runs."
        ),
    ),
    rpc(
        "model_key.local_servers",
        local_servers,
        (
            "Local model servers detected on standard loopback ports (Ollama :11434 and LM"
            " Studio :1234) on self-hosted Atlas, with their tool-capable models. Empty on"
            " hosted Atlas."
        ),
    ),
)
