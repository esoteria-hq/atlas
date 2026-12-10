"""Settings › Models › Audio (Audio understanding) over /ws (`AUDIO_ANSWERS`): lists cloud and
local native audio models, verifies keys and local servers, and updates `config.yaml`'s
`audio_model:` and `audio_server:`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import audio_models, provider_keys
from atlas.api import model_setup_cards
from atlas.api.contracts.audio import (
    AudioGetParams,
    AudioKeyCheckView,
    AudioKeyResult,
    AudioModelParams,
    AudioModelView,
    AudioProviderParams,
    AudioProviderView,
    AudioRemoveServerParams,
    AudioSaveKeyParams,
    AudioSaveServerParams,
    AudioTestKeyParams,
    AudioView,
    LocalAudioServerView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.audio_models import AudioModel
from atlas.integrations import audio_providers

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def get(_: RpcConnection, __: AudioGetParams) -> AudioView:
    return view()


async def choose(connection: RpcConnection, params: AudioModelParams) -> AudioView:
    model = audio_models.choice(params.model)
    if model is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas doesn't know that audio model.")
    if not audio_models.is_ready(model):
        if model.provider.id == "model-server":
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                "Connect your local model server before Atlas listens to audio with it.",
            )
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"Add your {model.provider.name} key before Atlas listens to audio with it.",
        )
    audio_models.choose(model)
    model_setup_cards.carry_on_configured(
        connection.agent,
        connection.sessions,
        connection.database,
        "audio",
        now=connection.accounts.clock().timestamp(),
    )
    return view()


async def save_key(connection: RpcConnection, params: AudioSaveKeyParams) -> AudioKeyResult:
    model = audio_models.for_provider(params.provider, params.model)
    assert model.key is not None
    typed_key = params.key.get_secret_value() if params.key is not None else None
    if typed_key is not None:
        try:
            key = provider_keys.checked(typed_key)
        except provider_keys.KeyRefused as refused:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from None
    else:
        existing = provider_keys.value(model.key)
        if existing is None:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Paste your {model.provider.name} key.")
        key = existing
    check = await audio_providers.check_key(model.provider, key)
    if check.works:
        if typed_key is not None:
            provider_keys.save(model.key, key)
        if params.model is not None or audio_models.in_use() is None:
            audio_models.choose(model)
        model_setup_cards.carry_on_configured(
            connection.agent,
            connection.sessions,
            connection.database,
            "audio",
            now=connection.accounts.clock().timestamp(),
        )
    return AudioKeyResult(works=check.works, said=check.said, audio=view())


async def test_key(_: RpcConnection, params: AudioTestKeyParams) -> AudioKeyCheckView:
    model = audio_models.of_provider(params.provider)
    assert model.key is not None
    if params.key is not None:
        try:
            key = provider_keys.checked(params.key.get_secret_value())
        except provider_keys.KeyRefused as refused:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from None
    else:
        key = provider_keys.value(model.key)
        if key is None:
            return AudioKeyCheckView(
                works=False, said=f"Paste your {model.provider.name} key to test it."
            )
    check = await audio_providers.check_key(model.provider, key)
    return AudioKeyCheckView(works=check.works, said=check.said)


async def remove_key(_: RpcConnection, params: AudioProviderParams) -> AudioView:
    model = audio_models.of_provider(params.provider)
    assert model.key is not None
    provider_keys.remove(model.key)
    selected = audio_models.chosen()
    if selected is not None and selected.provider.id == params.provider:
        audio_models.forget()
    return view()


async def save_server(connection: RpcConnection, params: AudioSaveServerParams) -> AudioKeyResult:
    typed_key = params.key.get_secret_value().strip() if params.key is not None else None
    key = typed_key or provider_keys.value(audio_models.SERVER_KEY_NAME)
    if typed_key:
        try:
            key = provider_keys.checked(typed_key)
        except provider_keys.KeyRefused as refused:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from None
    check, normalized = await audio_providers.check_server(params.address, params.model, key)
    if check.works:
        audio_models.save_server(normalized, params.model, key=key if typed_key else None)
        model_setup_cards.carry_on_configured(
            connection.agent,
            connection.sessions,
            connection.database,
            "audio",
            now=connection.accounts.clock().timestamp(),
        )
    return AudioKeyResult(works=check.works, said=check.said, audio=view())


async def remove_server(_: RpcConnection, __: AudioRemoveServerParams) -> AudioView:
    audio_models.remove_server()
    return view()


def view() -> AudioView:
    active = audio_models.in_use()
    selected = audio_models.chosen()
    local = audio_models.server()
    return AudioView(
        chosen=active.id if active else None,
        models=[
            _row(
                selected
                if selected is not None and selected.provider.id == model.provider.id
                else model
            )
            for model in audio_models.CLOUD_CHOICES
        ],
        server=LocalAudioServerView(
            address=local.address if local else None,
            model=local.model if local else None,
            key_from=provider_keys.where(audio_models.SERVER_KEY_NAME),
            models=list(audio_models.SERVER_MODELS),
        ),
    )


def _row(model: AudioModel) -> AudioModelView:
    assert model.provider.id != "model-server"
    assert model.provider.keys_at is not None and model.key is not None
    return AudioModelView(
        id=model.id,
        name=model.name,
        provider=AudioProviderView(
            id=model.provider.id,
            name=model.provider.name,
            keys_at=model.provider.keys_at,
            key_from=provider_keys.where(model.key),
        ),
        cannot=model.cannot,
        model=model.model,
        models=list(model.provider.models),
    )


AUDIO_ANSWERS = (
    rpc(
        "audio.get",
        get,
        "Cloud and local native audio models, provider key status, and active model.",
    ),
    rpc(
        "audio.choose",
        choose,
        "Select the active audio understanding model when its key or local server is ready.",
    ),
    rpc(
        "audio.save_key",
        save_key,
        "Verify an audio provider key and save it sealed with your saved credentials.",
    ),
    rpc(
        "audio.test_key",
        test_key,
        "Test a typed or saved audio provider key without modifying saved settings.",
    ),
    rpc(
        "audio.remove_key",
        remove_key,
        "Remove a saved audio provider key and clear its active choice.",
    ),
    rpc(
        "audio.save_server",
        save_server,
        "Verify and save a local model server for audio understanding.",
    ),
    rpc(
        "audio.remove_server",
        remove_server,
        "Remove the local audio model server configuration and clear its active choice.",
    ),
)
