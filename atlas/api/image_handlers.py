"""Settings › Image over /ws (ws.HANDLERS takes them from IMAGE_ANSWERS): the image models
(`image_models`), the one in use (config.yaml's `image_model:`), and each provider's key, checked
with the provider's free read (`integrations.image_providers.check_key`) before it is kept in the
key file (`provider_keys`). A choice holds from the next picture on, since each reads it as it
starts. A key comes in only on the user's own save or test and never goes out; nothing here logs
one."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from atlas import image_models, provider_keys
from atlas.api import model_setup_cards
from atlas.api.contracts.image import (
    ImageGetParams,
    ImageKeyCheckView,
    ImageKeyResult,
    ImageModelParams,
    ImageModelView,
    ImageProviderParams,
    ImageProviderView,
    ImageSaveKeyParams,
    ImageTestKeyParams,
    ImageView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.harness import codex_subscription
from atlas.image_models import ImageModel
from atlas.integrations import image_providers
from atlas.store import model_keys

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def get(connection: RpcConnection, _: ImageGetParams) -> ImageView:
    return await view(connection.database)


async def choose(connection: RpcConnection, params: ImageModelParams) -> ImageView:
    model = image_models.choice(params.model)
    if model is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas doesn't know that image model.")
    if provider_keys.value(model.key) is None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"Add your {model.provider.name} key before Atlas makes pictures with it.",
        )
    image_models.choose(model)
    model_setup_cards.carry_on_configured(
        connection.agent,
        connection.sessions,
        connection.database,
        "image",
        now=connection.accounts.clock().timestamp(),
    )
    return await view(connection.database)


async def save_key(connection: RpcConnection, params: ImageSaveKeyParams) -> ImageKeyResult:
    model = image_models.for_provider(params.provider, params.model)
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
    check = await image_providers.check_key(model.provider, key)
    if check.works:
        if typed_key is not None:
            provider_keys.save(model.key, key)
        if params.model is not None or image_models.in_use() is None:
            image_models.choose(model)
        model_setup_cards.carry_on_configured(
            connection.agent,
            connection.sessions,
            connection.database,
            "image",
            now=connection.accounts.clock().timestamp(),
        )
    image = await view(connection.database)
    return ImageKeyResult(works=check.works, said=check.said, image=image)


async def test_key(_: RpcConnection, params: ImageTestKeyParams) -> ImageKeyCheckView:
    model = image_models.of_provider(params.provider)
    typed = params.key.get_secret_value().strip() if params.key else ""
    key = typed or provider_keys.value(model.key)
    if not key:
        return ImageKeyCheckView(
            works=False, said=f"Paste your {model.provider.name} key to test it."
        )
    check = await image_providers.check_key(model.provider, key)
    return ImageKeyCheckView(works=check.works, said=check.said)


async def remove_key(connection: RpcConnection, params: ImageProviderParams) -> ImageView:
    model = image_models.of_provider(params.provider)
    provider_keys.remove(model.key)
    chosen = image_models.chosen()
    if chosen is not None and chosen.provider == model.provider:
        image_models.forget()
    return await view(connection.database)


async def view(database: sqlite3.Connection) -> ImageView:
    """The models as they are now, and the one in use, else who makes the pictures without one."""
    in_use = image_models.in_use()
    return ImageView(
        chosen=in_use.id if in_use else None,
        draws=in_use is None and model_keys.runs_on_claude(database),
        on_plan=in_use is None and await codex_subscription.makes_pictures(database),
        models=[_model(model, in_use) for model in image_models.CHOICES],
    )


def _model(model: ImageModel, active: ImageModel | None) -> ImageModelView:
    selected = active if active is not None and active.provider.id == model.provider.id else model
    provider = model.provider
    choices = list(dict.fromkeys([selected.model, *provider.models]))
    return ImageModelView(
        id=selected.id,
        name=selected.name,
        provider=ImageProviderView(
            id=provider.id,
            name=provider.name,
            keys_at=provider.keys_at,
            key_from=provider_keys.where(provider.key),
        ),
        cannot=selected.cannot,
        model=selected.model,
        models=choices,
    )


IMAGE_ANSWERS = (
    rpc(
        "image.get",
        get,
        (
            "Every model Atlas can make pictures with, each with whether its provider's key is"
            " there and where from, and the one in use, or with none whether the user's ChatGPT"
            " plan makes them. Never a key."
        ),
    ),
    rpc(
        "image.choose",
        choose,
        (
            "Make pictures with this model from the next one on, no restart. Refused (invalid"
            " params) for a model Atlas doesn't know or one whose provider has no key."
        ),
    ),
    rpc(
        "image.save_key",
        save_key,
        (
            "Ask the provider about the user's key in its free read and keep it"
            " in the key file"  # allow-word: internals
            " only if the provider takes it; with nobody set up before, its model then makes"
            " the pictures. Refused (invalid params) when the text can't be a key; nothing is"
            " kept unless it works."
        ),
    ),
    rpc(
        "image.test_key",
        test_key,
        (
            "Ask the provider about the key typed, or the one saved for it, in the same free"
            " read Save makes, and say in a sentence whether it works. Keeps and changes"
            " nothing."
        ),
    ),
    rpc(
        "image.remove_key",
        remove_key,
        (
            "Forget the provider's key from the key file. When"  # allow-word: internals
            " its model made the pictures, nobody is chosen any more:"
            " OpenAI's key the engine was given makes them, else"  # allow-word: internals
            " nobody does."
        ),
    ),
)
