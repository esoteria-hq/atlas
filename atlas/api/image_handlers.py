"""Settings › Image over /ws (ws.HANDLERS takes them from IMAGE_ANSWERS): the image models
(`image_models`), the one in use (config.yaml's `image_model:`), and each provider's key, checked
with the provider's free read (`integrations.image_providers.check_key`) before it is kept in the
key file (`provider_keys`). A choice holds from the next picture on, since each reads it as it
starts. A key comes in only on the user's own save or test and never goes out; nothing here logs
one."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import image_models, provider_keys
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
from atlas.api.contracts.registry_image import (
    IMAGE_CHOOSE,
    IMAGE_GET,
    IMAGE_REMOVE_KEY,
    IMAGE_SAVE_KEY,
    IMAGE_TEST_KEY,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.image_models import ImageModel
from atlas.integrations import image_providers

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def get(_: RpcConnection, __: ImageGetParams) -> ImageView:
    return view()


async def choose(_: RpcConnection, params: ImageModelParams) -> ImageView:
    model = image_models.choice(params.model)
    if model is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas doesn't know that image model.")
    if provider_keys.value(model.key) is None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"Add your {model.provider.name} key before Atlas makes pictures with it.",
        )
    image_models.choose(model)
    return view()


async def save_key(_: RpcConnection, params: ImageSaveKeyParams) -> ImageKeyResult:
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
    return ImageKeyResult(works=check.works, said=check.said, image=view())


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


async def remove_key(_: RpcConnection, params: ImageProviderParams) -> ImageView:
    model = image_models.of_provider(params.provider)
    provider_keys.remove(model.key)
    chosen = image_models.chosen()
    if chosen is not None and chosen.provider == model.provider:
        image_models.forget()
    return view()


def view() -> ImageView:
    """The models as they are now, and the one in use."""
    in_use = image_models.in_use()
    return ImageView(
        chosen=in_use.id if in_use else None,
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
    answered_by(IMAGE_GET, get),
    answered_by(IMAGE_CHOOSE, choose),
    answered_by(IMAGE_SAVE_KEY, save_key),
    answered_by(IMAGE_TEST_KEY, test_key),
    answered_by(IMAGE_REMOVE_KEY, remove_key),
)
