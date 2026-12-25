"""Settings › Models › Embeddings over /ws (ws.HANDLERS takes them from EMBEDDING_ANSWERS): local
ONNX embedding downloads (`connection.accounts.embedding_downloads`), cloud provider keys verified
before saving (`integrations.cloud_embeddings.check_key`), and explicit fallback (`"off"`)."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from atlas import config, config_embeddings, embedding_models, local_embeddings, provider_keys
from atlas.api.contracts.embeddings import (
    CloudEmbeddingModelView,
    EmbeddingActiveMode,
    EmbeddingKeyResult,
    EmbeddingModelParams,
    EmbeddingProviderParams,
    EmbeddingProviderView,
    EmbeddingSaveKeyParams,
    EmbeddingsGetParams,
    EmbeddingsView,
    LocalEmbeddingModelView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.embedding_models import (
    OFF,
    CloudEmbeddingModel,
    EmbeddingModel,
    EmbeddingProvider,
    LocalEmbeddingModel,
)
from atlas.integrations import cloud_embeddings
from atlas.local_embeddings import LocalEmbeddingDownloads
from atlas.tools import skill_retrieval

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def get(connection: RpcConnection, __: EmbeddingsGetParams) -> EmbeddingsView:
    return view(connection.accounts.embedding_downloads)


async def choose(connection: RpcConnection, params: EmbeddingModelParams) -> EmbeddingsView:
    downloads = connection.accounts.embedding_downloads
    if params.model == OFF:
        config_embeddings.save_embedding_model(OFF)
        return view(downloads)
    model = embedding_models.choice(params.model)
    if model is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas doesn't know that embedding model.")
    if isinstance(model, LocalEmbeddingModel) and local_embeddings.on_disk(model) is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Download {model.name} before Atlas uses it.")
    if isinstance(model, CloudEmbeddingModel) and provider_keys.value(model.key) is None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"Add your {model.provider.name} key before Atlas uses it.",
        )
    config_embeddings.save_embedding_model(model.id)
    return view(downloads)


async def download(connection: RpcConnection, params: EmbeddingModelParams) -> EmbeddingsView:
    downloads = connection.accounts.embedding_downloads
    downloads.start(_local(params.model))
    return view(downloads)


async def cancel(connection: RpcConnection, params: EmbeddingModelParams) -> EmbeddingsView:
    downloads = connection.accounts.embedding_downloads
    await downloads.cancel(_local(params.model))
    return view(downloads)


async def delete(connection: RpcConnection, params: EmbeddingModelParams) -> EmbeddingsView:
    downloads = connection.accounts.embedding_downloads
    model = _local(params.model)
    if config_embeddings.active_embedding_model() == model:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"Atlas uses {model.name}. Switch to another model or built-in list before deleting.",
        )
    await downloads.delete(model)
    return view(downloads)


async def save_key(connection: RpcConnection, params: EmbeddingSaveKeyParams) -> EmbeddingKeyResult:
    downloads = connection.accounts.embedding_downloads
    model = embedding_models.for_provider(params.provider, params.model)
    typed_key = params.key.get_secret_value() if params.key is not None else None
    if typed_key is not None:
        try:
            key = provider_keys.checked(typed_key)
        except provider_keys.KeyRefused as refused:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from None
    else:
        existing = provider_keys.value(model.key)
        if existing is None:
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                f"Paste your {model.provider.name} key.",
            )
        key = existing
    check = await cloud_embeddings.check_key(model, key)
    if check.works:
        if typed_key is not None:
            provider_keys.save(model.key, key)
        if params.model is not None:
            config_embeddings.save_embedding_model(model.id)
    return EmbeddingKeyResult(works=check.works, said=check.said, embeddings=view(downloads))


async def test_key(
    connection: RpcConnection, params: EmbeddingProviderParams
) -> EmbeddingKeyResult:
    downloads = connection.accounts.embedding_downloads
    model = _model_of(params.provider)
    key = provider_keys.value(model.key)
    if key is None:
        said = f"There is no {model.provider.name} key to test. Add one first."
        return EmbeddingKeyResult(works=False, said=said, embeddings=view(downloads))
    check = await cloud_embeddings.check_key(model, key)
    return EmbeddingKeyResult(works=check.works, said=check.said, embeddings=view(downloads))


async def remove_key(connection: RpcConnection, params: EmbeddingProviderParams) -> EmbeddingsView:
    downloads = connection.accounts.embedding_downloads
    model = _model_of(params.provider)
    provider_keys.remove(model.key)
    explicit = config_embeddings.explicit_embedding_model()
    if isinstance(explicit, CloudEmbeddingModel) and explicit.provider == model.provider:
        config_embeddings.save_embedding_model(OFF)
    return view(downloads)


def view(downloads: LocalEmbeddingDownloads) -> EmbeddingsView:
    """The embedding models as they are now, with the active choice and mode."""
    active = config_embeddings.active_embedding_model()
    explicit = config_embeddings.explicit_embedding_model()
    mode: EmbeddingActiveMode = (
        "local"
        if isinstance(active, LocalEmbeddingModel)
        else "cloud"
        if isinstance(active, CloudEmbeddingModel)
        else "static"
    )
    chosen: str | None = active.id if active is not None else OFF if explicit == OFF else None
    return EmbeddingsView(
        chosen=chosen,
        active_mode=mode,
        local=[_local_view(model, downloads) for model in embedding_models.LOCAL],
        cloud=[_cloud_view(model, active) for model in embedding_models.CLOUD],
    )


def _cloud_view(
    model: CloudEmbeddingModel, active: EmbeddingModel | None
) -> CloudEmbeddingModelView:
    selected = (
        active
        if isinstance(active, CloudEmbeddingModel) and active.provider.id == model.provider.id
        else model
    )
    choices = list(dict.fromkeys([selected.model, *model.provider.models]))
    return CloudEmbeddingModelView(
        id=selected.id,
        name=selected.name,
        provider=_provider(model.provider),
        model=selected.model,
        models=choices,
    )


def _local_view(
    model: LocalEmbeddingModel, downloads: LocalEmbeddingDownloads
) -> LocalEmbeddingModelView:
    progress = downloads.progress(model)
    return LocalEmbeddingModelView(
        id=model.id,
        name=model.name,
        summary=model.summary,
        bytes=model.total_bytes,
        ram_mb=model.ram_mb,
        state=downloads.state(model),
        received=progress[0] if progress else None,
        total=progress[1] if progress else None,
    )


def _provider(provider: EmbeddingProvider) -> EmbeddingProviderView:
    return EmbeddingProviderView(
        id=provider.id,
        name=provider.name,
        keys_at=provider.keys_at,
        key_from=provider_keys.where(provider.key),
    )


def _local(model_id: str) -> LocalEmbeddingModel:
    model = embedding_models.choice(model_id)
    if not isinstance(model, LocalEmbeddingModel):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That isn't a local embedding model.")
    return model


def _model_of(provider_id: str) -> CloudEmbeddingModel:
    return next(model for model in embedding_models.CLOUD if model.provider.id == provider_id)


async def keep_ready(
    database: sqlite3.Connection,
    downloads: LocalEmbeddingDownloads,
    warmed: set[str],
) -> None:
    """Keep the default local embedding model downloaded on self-hosted machines and pre-warm the
    skill vector cache once any embedding model is active, and again when a turn left skills to
    embed, respecting explicit `"off"`."""
    explicit = config_embeddings.explicit_embedding_model()
    if explicit == OFF:
        return
    if (
        config.capabilities().local_embeddings
        and not isinstance(explicit, CloudEmbeddingModel)
        and config_embeddings.active_embedding_model() is None
    ):
        target = (
            explicit
            if isinstance(explicit, LocalEmbeddingModel)
            else embedding_models.DEFAULT_LOCAL
        )
        if local_embeddings.on_disk(target) is None and downloads.state(target) == "missing":
            downloads.start(target)
    active = config_embeddings.active_embedding_model()
    if active is not None and (active.id not in warmed or skill_retrieval.left_to_warm(active)):
        await skill_retrieval.warm_skill_cache(database)
        warmed.add(active.id)


EMBEDDING_ANSWERS = (
    rpc(
        "embeddings.get",
        get,
        (
            "Every embedding model Atlas supports, local ONNX download states, cloud provider"
            " key status, and which mode is active (`local`, `cloud`, or `static`). Never"
            " returns a key."
        ),
    ),
    rpc(
        "embeddings.choose",
        choose,
        (
            "Use this embedding model from the next chat on, or `off` to stay on the built-in"
            " static skill list. Refused (invalid params) for an unknown model, a local model"
            " not on disk yet, or a cloud model whose provider has no key."
        ),
    ),
    rpc(
        "embeddings.download",
        download,
        (
            "Start downloading a local ONNX embedding model in the background; embeddings.get"
            " reports its progress. Refused (invalid params) for an id that isn't a local"
            " embedding model."
        ),
    ),
    rpc(
        "embeddings.cancel",
        cancel,
        "Stop an in-progress local embedding model download; nothing partial stays on disk.",
    ),
    rpc(
        "embeddings.delete",
        delete,
        (
            "Delete a downloaded local embedding model from this computer. Refused (invalid"
            " params) while that model is active."
        ),
    ),
    rpc(
        "embeddings.save_key",
        save_key,
        ("Try the pasted key with a short embedding call and save it only if it works."),
    ),
    rpc(
        "embeddings.test_key",
        test_key,
        (
            "Try the provider's saved key on a short embedding call and report plainly whether"
            " it works."
        ),
    ),
    rpc(
        "embeddings.remove_key",
        remove_key,
        (
            "Remove the provider's saved key. If Atlas used that cloud model, falls"
            " back to an installed local model or the built-in static skill list."
        ),
    ),
)
