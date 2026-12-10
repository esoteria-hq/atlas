"""Settings › Models › Video over /ws (`VIDEO_ANSWERS`): lists cloud and local video understanding
models, verifies keys and local servers before saving, and updates `config.yaml`'s `video_model:`
and `video_server:`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import provider_keys, video_models
from atlas.api import model_setup_cards
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.video import (
    LocalVideoServerView,
    VideoGetParams,
    VideoKeyCheckView,
    VideoKeyResult,
    VideoModelParams,
    VideoModelView,
    VideoProviderParams,
    VideoProviderView,
    VideoRemoveServerParams,
    VideoSaveKeyParams,
    VideoSaveServerParams,
    VideoTestKeyParams,
    VideoView,
)
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.integrations import video_providers
from atlas.video_models import VideoModel

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def get(_: RpcConnection, __: VideoGetParams) -> VideoView:
    return view()


async def choose(connection: RpcConnection, params: VideoModelParams) -> VideoView:
    model = video_models.choice(params.model)
    if model is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas doesn't know that video model.")
    if not video_models.is_ready(model):
        if model.provider.id == "model-server":
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                "Connect your local model server before Atlas watches videos with it.",
            )
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"Add your {model.provider.name} key before Atlas watches videos with it.",
        )
    video_models.choose(model)
    model_setup_cards.carry_on_configured(
        connection.agent,
        connection.sessions,
        connection.database,
        "video",
        now=connection.accounts.clock().timestamp(),
    )
    return view()


async def save_key(connection: RpcConnection, params: VideoSaveKeyParams) -> VideoKeyResult:
    model = video_models.for_provider(params.provider, params.model)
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
    check = await video_providers.check_key(model.provider, key)
    if check.works:
        if typed_key is not None:
            provider_keys.save(model.key, key)
        if params.model is not None or video_models.in_use() is None:
            video_models.choose(model)
        model_setup_cards.carry_on_configured(
            connection.agent,
            connection.sessions,
            connection.database,
            "video",
            now=connection.accounts.clock().timestamp(),
        )
    return VideoKeyResult(works=check.works, said=check.said, video=view())


async def test_key(_: RpcConnection, params: VideoTestKeyParams) -> VideoKeyCheckView:
    model = video_models.of_provider(params.provider)
    assert model.key is not None
    if params.key is not None:
        try:
            key = provider_keys.checked(params.key.get_secret_value())
        except provider_keys.KeyRefused as refused:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from None
    else:
        key = provider_keys.value(model.key)
        if key is None:
            return VideoKeyCheckView(
                works=False, said=f"Paste your {model.provider.name} key to test it."
            )
    check = await video_providers.check_key(model.provider, key)
    return VideoKeyCheckView(works=check.works, said=check.said)


async def remove_key(_: RpcConnection, params: VideoProviderParams) -> VideoView:
    model = video_models.of_provider(params.provider)
    assert model.key is not None
    provider_keys.remove(model.key)
    selected = video_models.chosen()
    if selected is not None and selected.provider.id == params.provider:
        video_models.forget()
    return view()


async def save_server(connection: RpcConnection, params: VideoSaveServerParams) -> VideoKeyResult:
    typed_key = params.key.get_secret_value().strip() if params.key is not None else None
    key = typed_key or provider_keys.value(video_models.SERVER_KEY_NAME)
    if typed_key:
        try:
            key = provider_keys.checked(typed_key)
        except provider_keys.KeyRefused as refused:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from None
    check, normalized = await video_providers.check_server(params.address, params.model, key)
    if check.works:
        video_models.save_server(normalized, params.model, key=key if typed_key else None)
        model_setup_cards.carry_on_configured(
            connection.agent,
            connection.sessions,
            connection.database,
            "video",
            now=connection.accounts.clock().timestamp(),
        )
    return VideoKeyResult(works=check.works, said=check.said, video=view())


async def remove_server(_: RpcConnection, __: VideoRemoveServerParams) -> VideoView:
    video_models.remove_server()
    return view()


def view() -> VideoView:
    active = video_models.in_use()
    selected = video_models.chosen()
    local = video_models.server()
    return VideoView(
        chosen=active.id if active else None,
        models=[
            _row(
                selected
                if selected is not None and selected.provider.id == model.provider.id
                else model
            )
            for model in video_models.CLOUD_CHOICES
        ],
        server=LocalVideoServerView(
            address=local.address if local else None,
            model=local.model if local else None,
            key_from=provider_keys.where(video_models.SERVER_KEY_NAME),
            models=list(video_models.SERVER_MODELS),
        ),
    )


def _row(model: VideoModel) -> VideoModelView:
    assert model.provider.id != "model-server"
    assert model.provider.keys_at is not None and model.key is not None
    return VideoModelView(
        id=model.id,
        name=model.name,
        provider=VideoProviderView(
            id=model.provider.id,
            name=model.provider.name,
            keys_at=model.provider.keys_at,
            key_from=provider_keys.where(model.key),
        ),
        mode=model.mode,
        cannot=model.cannot,
        model=model.model,
        models=list(model.provider.models),
    )


VIDEO_ANSWERS = (
    rpc(
        "video.get",
        get,
        "Cloud and local video understanding models, provider key status, and active model.",
    ),
    rpc(
        "video.choose",
        choose,
        "Select the active video understanding model when its key or local server is ready.",
    ),
    rpc(
        "video.save_key",
        save_key,
        "Verify a video provider key and save it sealed with your saved credentials.",
    ),
    rpc(
        "video.test_key",
        test_key,
        "Test a typed or saved video provider key without modifying saved settings.",
    ),
    rpc(
        "video.remove_key",
        remove_key,
        "Remove a saved video provider key and clear its active choice.",
    ),
    rpc(
        "video.save_server",
        save_server,
        "Verify and save a local vision model server for video understanding.",
    ),
    rpc(
        "video.remove_server",
        remove_server,
        "Remove the local video model server configuration and clear its active choice.",
    ),
)
