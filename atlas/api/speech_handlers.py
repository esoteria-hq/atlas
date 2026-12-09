"""Settings › Speech over /ws (ws.HANDLERS takes them from SPEECH_ANSWERS): the speech models
(`speech_models`), the one chosen (config.yaml's `voice: speech_model:`), the local ones'
downloads on this engine (`connection.accounts.speech_downloads`), and each cloud provider's key,
tried on Atlas's short clip (`voice.cloud_speech.check_key`) before it is kept in the key file
(`provider_keys`). A choice holds from the next press, file or meeting on, since each reads it as
it starts. A key comes in only on the user's own save and never goes out; nothing here logs one."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import config, local_models, provider_keys, speech_models
from atlas.api.contracts.registry_speech import (
    SPEECH_CANCEL,
    SPEECH_CHOOSE,
    SPEECH_DELETE,
    SPEECH_DOWNLOAD,
    SPEECH_GET,
    SPEECH_REMOVE_KEY,
    SPEECH_SAVE_KEY,
    SPEECH_TEST_KEY,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.speech import (
    CloudSpeechModelView,
    LocalSpeechModelView,
    SpeechGetParams,
    SpeechKeyResult,
    SpeechModelParams,
    SpeechProviderParams,
    SpeechProviderView,
    SpeechSaveKeyParams,
    SpeechView,
)
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.config_voice import explicit_speech_model, speech_model
from atlas.local_models import LocalModels
from atlas.speech_models import CloudModel, LocalSpeechModel, SpeechProvider
from atlas.voice import cloud_speech, speech_keys

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def get(connection: RpcConnection, __: SpeechGetParams) -> SpeechView:
    return view(connection.accounts.speech_downloads)


async def choose(connection: RpcConnection, params: SpeechModelParams) -> SpeechView:
    model = speech_models.choice(params.model)
    if model is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas doesn't know that speech model.")
    if isinstance(model, LocalSpeechModel) and local_models.on_disk(model) is None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, f"Download {model.name} before Atlas listens with it."
        )
    if isinstance(model, CloudModel) and provider_keys.value(model.key) is None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"Add your {model.provider.name} key before Atlas listens with it.",
        )
    config.save_speech_model(model.id)
    return view(connection.accounts.speech_downloads)


async def download(connection: RpcConnection, params: SpeechModelParams) -> SpeechView:
    models = connection.accounts.speech_downloads
    models.start(_local(params.model))
    return view(models)


async def cancel(connection: RpcConnection, params: SpeechModelParams) -> SpeechView:
    models = connection.accounts.speech_downloads
    await models.cancel(_local(params.model))
    return view(models)


async def delete(connection: RpcConnection, params: SpeechModelParams) -> SpeechView:
    models = connection.accounts.speech_downloads
    model = _local(params.model)
    if speech_model() == model:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"Atlas listens with {model.name}. Choose another model before deleting it.",
        )
    await models.delete(model)
    return view(models)


async def save_key(connection: RpcConnection, params: SpeechSaveKeyParams) -> SpeechKeyResult:
    models = connection.accounts.speech_downloads
    model = speech_models.for_provider(params.provider, params.model)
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
    check = await cloud_speech.check_key(model, key)
    if check.works:
        # Keep the local default pinned when saving a Deepgram key before the user clicks Use, so
        # restarting the engine with the new key in keys.env doesn't switch them to Deepgram.
        keep_local = (
            params.model is None
            and speech_models.runtime_supported()
            and model == speech_models.DEEPGRAM_NOVA_3
            and explicit_speech_model() is None
            and speech_model() == speech_models.DEFAULT
        )
        if typed_key is not None:
            provider_keys.save(model.key, key)
        if params.model is not None:
            config.save_speech_model(model.id)
        elif keep_local:
            config.save_speech_model(speech_models.DEFAULT.id)
    return SpeechKeyResult(works=check.works, said=check.said, speech=view(models))


async def test_key(connection: RpcConnection, params: SpeechProviderParams) -> SpeechKeyResult:
    models = connection.accounts.speech_downloads
    model = _model_of(params.provider)
    key = provider_keys.value(model.key)
    if key is None:
        said = f"There is no {model.provider.name} key to test. Add one first."
        return SpeechKeyResult(works=False, said=said, speech=view(models))
    check = await cloud_speech.check_key(model, key)
    return SpeechKeyResult(works=check.works, said=check.said, speech=view(models))


async def remove_key(connection: RpcConnection, params: SpeechProviderParams) -> SpeechView:
    models = connection.accounts.speech_downloads
    model = _model_of(params.provider)
    provider_keys.remove(model.key)
    chosen = speech_model()
    if isinstance(chosen, CloudModel) and chosen.provider == model.provider:
        config.save_speech_model(speech_models.DEFAULT.id)
    return view(models)


def view(models: LocalModels) -> SpeechView:
    """The models as they are now, the chosen one's id first among what the page reads."""
    active = (
        speech_model() if speech_models.runtime_supported() else speech_keys.active_speech_model()
    )
    return SpeechView(
        chosen=active.id,
        local=[_local_view(model, models) for model in speech_models.LOCAL],
        cloud=[_cloud_view(model, active) for model in speech_models.CLOUD],
    )


def _cloud_view(model: CloudModel, active: speech_models.SpeechModel) -> CloudSpeechModelView:
    selected = (
        active
        if isinstance(active, CloudModel) and active.provider.id == model.provider.id
        else model
    )
    choices = list(dict.fromkeys([selected.model, *model.provider.models]))
    return CloudSpeechModelView(
        id=selected.id,
        name=selected.name,
        provider=_provider(model.provider),
        model=selected.model,
        models=choices,
    )


def _local_view(model: LocalSpeechModel, models: LocalModels) -> LocalSpeechModelView:
    progress = models.progress(model)
    return LocalSpeechModelView(
        id=model.id,
        name=model.name,
        languages=model.languages,
        languages_said=model.languages_said,
        bytes=model.weights.size,
        state=models.state(model),
        received=progress[0] if progress else None,
        total=progress[1] if progress else None,
    )


def _provider(provider: SpeechProvider) -> SpeechProviderView:
    return SpeechProviderView(
        id=provider.id,
        name=provider.name,
        keys_at=provider.keys_at,
        key_from=provider_keys.where(provider.key),
    )


def _local(model_id: str) -> LocalSpeechModel:
    model = speech_models.choice(model_id)
    if not isinstance(model, LocalSpeechModel):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That isn't a model on this computer.")
    return model


def _model_of(provider_id: str) -> CloudModel:
    return next(model for model in speech_models.CLOUD if model.provider.id == provider_id)


SPEECH_ANSWERS = (
    answered_by(SPEECH_GET, get),
    answered_by(SPEECH_CHOOSE, choose),
    answered_by(SPEECH_DOWNLOAD, download),
    answered_by(SPEECH_CANCEL, cancel),
    answered_by(SPEECH_DELETE, delete),
    answered_by(SPEECH_SAVE_KEY, save_key),
    answered_by(SPEECH_TEST_KEY, test_key),
    answered_by(SPEECH_REMOVE_KEY, remove_key),
)
