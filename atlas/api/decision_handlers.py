"""Settings › Models › Decision over `/ws`: read, choose any provider/model, and remove keys."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from atlas import config, decision_models, provider_keys
from atlas.api.contracts.decision import (
    DecisionChooseParams,
    DecisionGetParams,
    DecisionMode,
    DecisionProviderView,
    DecisionRemoveKeyParams,
    DecisionView,
    DedicatedDecisionProviderId,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import model_keys

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _language_provider(database: sqlite3.Connection) -> tuple[str | None, str | None]:
    saved = model_keys.saved(database)
    if saved is None or saved.refused_at is not None:
        return None, None
    server_url = saved.server.address if saved.server is not None else None
    return saved.provider, server_url


def _provider_view(
    spec: decision_models.DecisionProviderSpec,
    setting: config.DecisionModel,
    *,
    lang_provider: str | None,
    lang_server_url: str | None,
) -> DecisionProviderView:
    key_from = provider_keys.where(spec.key) if spec.key else None
    reuses_language = (
        spec.language_provider_id is not None and lang_provider == spec.language_provider_id
    )
    active_here = setting.provider == spec.id
    selected_model = setting.model if active_here and setting.model else spec.default_model
    models = list(dict.fromkeys([selected_model, *spec.models]))
    if spec.is_local:
        base_url = (
            setting.base_url
            if active_here and setting.base_url
            else (lang_server_url if reuses_language else None)
        )
        connected = base_url is not None
    else:
        base_url = spec.base_url
        connected = key_from is not None or reuses_language
    return DecisionProviderView(
        id=spec.id,
        name=spec.name,
        badge=spec.badge,
        models=models,
        selected_model=selected_model,
        key_from=key_from,
        reuses_language_key=reuses_language,
        base_url=base_url,
        is_local=spec.is_local,
        keys_at=spec.keys_at,
        connected=connected,
    )


def _view(database: sqlite3.Connection) -> DecisionView:
    setting = config.decision_model()
    lang_provider, lang_server_url = _language_provider(database)
    providers = [
        _provider_view(
            spec,
            setting,
            lang_provider=lang_provider,
            lang_server_url=lang_server_url,
        )
        for spec in decision_models.PROVIDERS
    ]
    by_id = {item.id: item for item in providers}

    mode: DecisionMode
    active_provider: DedicatedDecisionProviderId | None = None
    active_model: str | None = None
    active_label: str

    if setting.provider == "off":
        mode = "none"
        active_label = "None · Triggers go straight to your Language model"
    elif setting.provider == "llm":
        mode = "same_as_language"
        active_label = "Filter with my Language model"
    elif setting.provider == "auto":
        typesafe = by_id["typesafe"]
        if typesafe.connected:
            mode = "provider"
            active_provider = "typesafe"
            active_model = setting.model or typesafe.selected_model
            active_label = f"{typesafe.name} · {active_model}"
        else:
            mode = "same_as_language"
            active_label = "Filter with my Language model"
    else:
        spec = decision_models.spec_of(setting.provider)
        assert spec is not None
        mode = "provider"
        active_provider = spec.id
        active_model = setting.model or spec.default_model
        active_label = f"{spec.name} · {active_model}"

    return DecisionView(
        mode=mode,
        raw_provider=setting.provider,
        active_provider=active_provider,
        active_model=active_model,
        active_label=active_label,
        base_url=setting.base_url,
        providers=providers,
    )


async def _get(connection: RpcConnection, _: DecisionGetParams) -> DecisionView:
    return _view(connection.database)


async def _choose(connection: RpcConnection, params: DecisionChooseParams) -> DecisionView:
    spec = decision_models.spec_of(params.provider)
    if spec is not None:
        lang_provider, lang_server_url = _language_provider(connection.database)
        if spec.is_local:
            effective_url = params.base_url or (
                lang_server_url if lang_provider == spec.language_provider_id else None
            )
            try:
                decision_models.save_choice(
                    params.provider,
                    model=params.model,
                    base_url=effective_url,
                )
            except ValueError as error:
                raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
            return _view(connection.database)

        typed_key = params.key.get_secret_value() if params.key is not None else None
        if typed_key is not None and typed_key.strip():
            try:
                checked_key = provider_keys.checked(typed_key)
            except provider_keys.KeyRefused as refused:
                raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from None
            provider_keys.save(spec.key, checked_key)
        else:
            has_key = decision_models.key_for(spec) is not None or (
                spec.language_provider_id is not None and lang_provider == spec.language_provider_id
            )
            if not has_key:
                raise RpcError(
                    RpcErrorCode.INVALID_PARAMS,
                    f"Paste your {spec.name} API key before using it for decisions.",
                )

    try:
        decision_models.save_choice(
            params.provider,
            model=params.model,
            base_url=params.base_url,
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    return _view(connection.database)


async def _remove_key(connection: RpcConnection, params: DecisionRemoveKeyParams) -> DecisionView:
    spec = decision_models.spec_of(params.provider)
    if spec is None or not spec.key:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This provider has no saved API key to remove.")
    provider_keys.remove(spec.key)
    setting = config.decision_model()
    lang_provider, _ = _language_provider(connection.database)
    still_connected = decision_models.key_for(spec) is not None or (
        spec.language_provider_id is not None and lang_provider == spec.language_provider_id
    )
    if setting.provider == spec.id and not still_connected:
        decision_models.save_choice("off")
    return _view(connection.database)


DECISION_ANSWERS = (
    rpc(
        "decision.get",
        _get,
        "Read the active ambient Decision model and all supported dedicated decision providers.",
    ),
    rpc(
        "decision.choose",
        _choose,
        (
            "Choose None (direct to language model), same as Language, or any dedicated "
            "decision provider."
        ),
    ),
    rpc(
        "decision.remove_key",
        _remove_key,
        "Remove a saved API key for a dedicated decision provider.",
    ),
)
