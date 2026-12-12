"""Settings › Speech over /ws (ws.HANDLERS takes them from SPEECH_ANSWERS): the speech models
(`speech_models`), the one chosen (config.yaml's `voice: speech_model:`), the local ones'
downloads on this engine (`connection.accounts.speech_downloads`), and each cloud provider's key,
tried on Atlas's short clip (`voice.cloud_speech.check_key`) before it is kept in the key file
(`provider_keys`). A choice holds from the next press, file or meeting on, since each reads it as
it starts. A key comes in only on the user's own save and never goes out; nothing here logs one."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import config, local_models, provider_keys, speech_models
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.speech import (
    CloudSpeechModelView,
    LocalSpeechModelView,
    SpeechGetParams,
    SpeechKeyResult,
    SpeechLanguageOption,
    SpeechModelParams,
    SpeechPreferencesParams,
    SpeechProviderParams,
    SpeechProviderView,
    SpeechSaveKeyParams,
    SpeechView,
    SpeechVoiceOption,
)
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.config_voice import (
    SPEECH_LANGUAGE_OPTIONS,
    SPEECH_VOICE_OPTIONS,
    configured_voice_language,
    explicit_speech_model,
    speech_model,
)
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


_LANGUAGE_CODES = frozenset(code for code, _ in SPEECH_LANGUAGE_OPTIONS)
_VOICE_IDS = frozenset(voice_id for voice_id, _, _ in SPEECH_VOICE_OPTIONS)


async def set_preferences(connection: RpcConnection, params: SpeechPreferencesParams) -> SpeechView:
    if params.language is None and params.voice is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Choose a speech language or voice to save.")
    if params.language is not None and params.language.strip().lower() not in _LANGUAGE_CODES:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas doesn't know that speech language.")
    if params.voice is not None and params.voice.strip() not in _VOICE_IDS:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas doesn't know that voice.")
    config.save_voice_preferences(language=params.language, voice=params.voice)
    return view(connection.accounts.speech_downloads)


def view(models: LocalModels) -> SpeechView:
    """The models as they are now, the chosen one's id first among what the page reads."""
    active = (
        speech_model() if speech_models.runtime_supported() else speech_keys.active_speech_model()
    )
    return SpeechView(
        chosen=active.id,
        local=[_local_view(model, models) for model in speech_models.LOCAL],
        cloud=[_cloud_view(model, active) for model in speech_models.CLOUD],
        language=configured_voice_language(),
        voice=config.speech_voice(),
        languages=[
            SpeechLanguageOption(code=code, name=name) for code, name in SPEECH_LANGUAGE_OPTIONS
        ],
        voices=[
            SpeechVoiceOption(id=voice_id, name=name, note=note)
            for voice_id, name, note in SPEECH_VOICE_OPTIONS
        ],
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
    rpc(
        "speech.get",
        get,
        (
            "Every speech model Atlas can hear the user with, local ones with their downloads"
            " and cloud ones with whether their provider's key is there, and the one chosen."
            " Never a key."
        ),
    ),
    rpc(
        "speech.choose",
        choose,
        (
            "Listen with this model from the next press, file or meeting on, no restart."
            " Refused (invalid params) for a model Atlas doesn't know, a local one not on this"
            " computer yet, or a cloud one whose provider has no key."
        ),
    ),
    rpc(
        "speech.download",
        download,
        (
            "Start downloading a local model in the engine's background; speech.get says how"
            " far it has got. Refused (invalid params) for an id that isn't a local model."
        ),
    ),
    rpc(
        "speech.cancel",
        cancel,
        (
            "Stop a local model's download; nothing half-fetched stays. Refused (invalid"
            " params) for an id that isn't a local model."
        ),
    ),
    rpc(
        "speech.delete",
        delete,
        (
            "Delete a local model from this computer. Refused (invalid params) for the model"
            " Atlas listens with now, or an id that isn't a local model."
        ),
    ),
    rpc(
        "speech.save_key",
        save_key,
        (
            "Try the user's key on Atlas's short built-in clip with the provider's model and"
            " keep it in the key file only if the provider heard it."  # allow-word: internals
            " Refused (invalid params)"
            " when the text can't be a key; nothing is kept unless it works."
        ),
    ),
    rpc(
        "speech.test_key",
        test_key,
        (
            "Try the provider's saved key on Atlas's short built-in clip and say plainly"
            " whether it works. Keeps nothing."
        ),
    ),
    rpc(
        "speech.remove_key",
        remove_key,
        (
            "Forget the provider's key from the key file. When Atlas"  # allow-word: internals
            " listened with that"
            " provider, it listens with the local default again."
        ),
    ),
    rpc(
        "speech.set_preferences",
        set_preferences,
        (
            "Save the user's speech recognition language (`auto` for multilingual auto-detect) "
            "and/or Deepgram Aura-2 voice-memo voice. Holds from the next take or memo on."
        ),
    ),
)
