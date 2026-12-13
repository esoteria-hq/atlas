"""Settings › Speech over /ws (ws.HANDLERS takes them from SPEECH_ANSWERS): the speech models
(`speech_models`), the one chosen (config.yaml's `voice: speech_model:`), the local ones'
downloads on this engine (`connection.accounts.speech_downloads` and
`connection.accounts.tts_downloads`), each cloud provider's key, and the voice-memo speaking
backend (local Kokoro-82M ONNX default, optional local TTS server, or Deepgram Aura-2)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import config, local_models, provider_keys, speech_models, tts_models
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.speech import (
    CloudSpeechModelView,
    CloudTtsView,
    LocalSpeechModelView,
    LocalTtsModelView,
    LocalTtsServerView,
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
    TtsModelParams,
    TtsRemoveServerParams,
    TtsSaveServerParams,
    TtsServerResult,
    TtsView,
)
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.config_voice import (
    SPEECH_LANGUAGE_OPTIONS,
    configured_tts_model,
    configured_tts_server,
    configured_voice_language,
    explicit_speech_model,
    speech_model,
    tts_choice,
)
from atlas.integrations import tts_server
from atlas.local_models import LocalModels
from atlas.local_tts import LocalTtsDownloads
from atlas.speech_models import CloudModel, LocalSpeechModel, SpeechProvider
from atlas.tts_models import (
    DEEPGRAM_AURA_2,
    DEFAULT_LOCAL,
    SERVER_ID,
    SERVER_KEY_NAME,
    SERVER_MODELS,
    DeepgramTtsChoice,
    LocalTtsChoice,
    ServerTtsChoice,
    TtsVoice,
)
from atlas.voice import cloud_speech, speech_keys

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def get(connection: RpcConnection, __: SpeechGetParams) -> SpeechView:
    return view(connection.accounts.speech_downloads, connection.accounts.tts_downloads)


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
    return view(connection.accounts.speech_downloads, connection.accounts.tts_downloads)


async def download(connection: RpcConnection, params: SpeechModelParams) -> SpeechView:
    models = connection.accounts.speech_downloads
    models.start(_local(params.model))
    return view(models, connection.accounts.tts_downloads)


async def cancel(connection: RpcConnection, params: SpeechModelParams) -> SpeechView:
    models = connection.accounts.speech_downloads
    await models.cancel(_local(params.model))
    return view(models, connection.accounts.tts_downloads)


async def delete(connection: RpcConnection, params: SpeechModelParams) -> SpeechView:
    models = connection.accounts.speech_downloads
    model = _local(params.model)
    if speech_model() == model:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"Atlas listens with {model.name}. Choose another model before deleting it.",
        )
    await models.delete(model)
    return view(models, connection.accounts.tts_downloads)


async def save_key(connection: RpcConnection, params: SpeechSaveKeyParams) -> SpeechKeyResult:
    models = connection.accounts.speech_downloads
    tts_downloads = connection.accounts.tts_downloads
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
        # Keep the local defaults pinned when saving a Deepgram key before the user clicks Use, so
        # restarting the engine with the new key in keys.env doesn't switch them off local.
        keep_local = (
            params.model is None
            and speech_models.runtime_supported()
            and model == speech_models.DEEPGRAM_NOVA_3
            and explicit_speech_model() is None
            and speech_model() == speech_models.DEFAULT
        )
        keep_local_tts = (
            model.provider.id == "deepgram"
            and configured_tts_model() is None
            and isinstance(tts_choice(), LocalTtsChoice)
        )
        if typed_key is not None:
            provider_keys.save(model.key, key)
        if params.model is not None:
            config.save_speech_model(model.id)
        elif keep_local:
            config.save_speech_model(speech_models.DEFAULT.id)
        if keep_local_tts:
            config.save_tts_model(DEFAULT_LOCAL.id)
    return SpeechKeyResult(works=check.works, said=check.said, speech=view(models, tts_downloads))


async def test_key(connection: RpcConnection, params: SpeechProviderParams) -> SpeechKeyResult:
    models = connection.accounts.speech_downloads
    tts_downloads = connection.accounts.tts_downloads
    model = _model_of(params.provider)
    key = provider_keys.value(model.key)
    if key is None:
        said = f"There is no {model.provider.name} key to test. Add one first."
        return SpeechKeyResult(works=False, said=said, speech=view(models, tts_downloads))
    check = await cloud_speech.check_key(model, key)
    return SpeechKeyResult(works=check.works, said=check.said, speech=view(models, tts_downloads))


async def remove_key(connection: RpcConnection, params: SpeechProviderParams) -> SpeechView:
    models = connection.accounts.speech_downloads
    tts_downloads = connection.accounts.tts_downloads
    model = _model_of(params.provider)
    provider_keys.remove(model.key)
    chosen = speech_model()
    if isinstance(chosen, CloudModel) and chosen.provider == model.provider:
        config.save_speech_model(speech_models.DEFAULT.id)
    if model.provider.id == "deepgram" and isinstance(tts_choice(), DeepgramTtsChoice):
        config.save_tts_model(DEFAULT_LOCAL.id)
    return view(models, tts_downloads)


async def tts_choose(connection: RpcConnection, params: TtsModelParams) -> SpeechView:
    target = params.model.strip()
    if not tts_models.is_known_backend(target):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas doesn't know that voice-memo engine.")
    if target == SERVER_ID and configured_tts_server() is None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Connect your local TTS server before Atlas speaks with it.",
        )
    if target == DEEPGRAM_AURA_2.id and provider_keys.value(DEEPGRAM_AURA_2.key) is None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Add your Deepgram key before Atlas speaks with Deepgram Aura-2.",
        )
    config.save_tts_model(target)
    return view(connection.accounts.speech_downloads, connection.accounts.tts_downloads)


async def tts_download(connection: RpcConnection, params: TtsModelParams) -> SpeechView:
    model = _local_tts(params.model)
    connection.accounts.tts_downloads.start(model)
    return view(connection.accounts.speech_downloads, connection.accounts.tts_downloads)


async def tts_cancel(connection: RpcConnection, params: TtsModelParams) -> SpeechView:
    model = _local_tts(params.model)
    await connection.accounts.tts_downloads.cancel(model)
    return view(connection.accounts.speech_downloads, connection.accounts.tts_downloads)


async def tts_delete(connection: RpcConnection, params: TtsModelParams) -> SpeechView:
    model = _local_tts(params.model)
    await connection.accounts.tts_downloads.delete(model)
    return view(connection.accounts.speech_downloads, connection.accounts.tts_downloads)


async def tts_save_server(
    connection: RpcConnection, params: TtsSaveServerParams
) -> TtsServerResult:
    typed_key = params.key.get_secret_value().strip() if params.key is not None else None
    key = typed_key or provider_keys.value(SERVER_KEY_NAME)
    if typed_key:
        try:
            key = provider_keys.checked(typed_key)
        except provider_keys.KeyRefused as refused:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from None
    check, normalized = await tts_server.check_server(
        params.address,
        model=params.model,
        voice=params.voice,
        key=key,
    )
    if check.works:
        if typed_key:
            provider_keys.save(SERVER_KEY_NAME, typed_key)
        config.save_tts_server(normalized, model=params.model, voice=params.voice)
    return TtsServerResult(
        works=check.works,
        said=check.said,
        speech=view(connection.accounts.speech_downloads, connection.accounts.tts_downloads),
    )


async def tts_remove_server(connection: RpcConnection, __: TtsRemoveServerParams) -> SpeechView:
    provider_keys.remove(SERVER_KEY_NAME)
    config.remove_tts_server()
    return view(connection.accounts.speech_downloads, connection.accounts.tts_downloads)


_LANGUAGE_CODES = frozenset(code for code, _ in SPEECH_LANGUAGE_OPTIONS)


async def set_preferences(connection: RpcConnection, params: SpeechPreferencesParams) -> SpeechView:
    if params.language is None and params.voice is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Choose a speech language or voice to save.")
    if params.language is not None and params.language.strip().lower() not in _LANGUAGE_CODES:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas doesn't know that speech language.")
    if params.voice is not None:
        cleaned_voice = params.voice.strip()
        active = tts_choice()
        if tts_models.local_voice(cleaned_voice) is not None:
            config.save_tts_model(DEFAULT_LOCAL.id)
            config.save_voice_preferences(language=params.language, voice=cleaned_voice)
        elif tts_models.deepgram_voice(cleaned_voice) is not None:
            config.save_tts_model(DEEPGRAM_AURA_2.id)
            config.save_voice_preferences(language=params.language, voice=cleaned_voice)
        elif isinstance(active, ServerTtsChoice) and cleaned_voice:
            config.save_tts_server(active.address, model=active.model, voice=cleaned_voice)
            if params.language is not None:
                config.save_voice_preferences(language=params.language)
        else:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas doesn't know that voice.")
    else:
        config.save_voice_preferences(language=params.language)
    return view(connection.accounts.speech_downloads, connection.accounts.tts_downloads)


def view(models: LocalModels, tts_downloads: LocalTtsDownloads | None = None) -> SpeechView:
    """The models as they are now, the chosen one's id first among what the page reads."""
    active = (
        speech_model() if speech_models.runtime_supported() else speech_keys.active_speech_model()
    )
    active_tts = tts_choice()
    tts_state = _tts_view(active_tts, tts_downloads or LocalTtsDownloads())
    voice_options = (
        tts_state.cloud.voices
        if isinstance(active_tts, DeepgramTtsChoice)
        else tts_state.local.voices
    )
    return SpeechView(
        chosen=active.id,
        local=[_local_view(model, models) for model in speech_models.LOCAL],
        cloud=[_cloud_view(model, active) for model in speech_models.CLOUD],
        language=configured_voice_language(),
        voice=active_tts.voice,
        languages=[
            SpeechLanguageOption(code=code, name=name) for code, name in SPEECH_LANGUAGE_OPTIONS
        ],
        voices=voice_options,
        tts=tts_state,
    )


def _voice_options(voices: tuple[TtsVoice, ...]) -> list[SpeechVoiceOption]:
    return [SpeechVoiceOption(id=v.id, name=v.name, note=v.note) for v in voices]


def _tts_view(active: tts_models.TtsChoice, downloads: LocalTtsDownloads) -> TtsView:
    progress = downloads.progress(DEFAULT_LOCAL)
    server = configured_tts_server()
    initial_models: list[str] = [server.model] if server is not None else []
    server_models = list(dict.fromkeys([*initial_models, *SERVER_MODELS]))
    return TtsView(
        chosen=active.backend_id,
        voice=active.voice,
        local=LocalTtsModelView(
            id=DEFAULT_LOCAL.id,
            name=DEFAULT_LOCAL.name,
            summary=DEFAULT_LOCAL.summary,
            bytes=DEFAULT_LOCAL.total_bytes,
            state=downloads.state(DEFAULT_LOCAL),
            received=progress[0] if progress else None,
            total=progress[1] if progress else None,
            voices=_voice_options(DEFAULT_LOCAL.voices),
        ),
        server=LocalTtsServerView(
            address=server.address if server else None,
            model=server.model if server else None,
            voice=server.voice if server else None,
            models=server_models,
            key_from=provider_keys.where(SERVER_KEY_NAME),
        ),
        cloud=CloudTtsView(
            id=DEEPGRAM_AURA_2.id,
            name=DEEPGRAM_AURA_2.name,
            available=provider_keys.value(DEEPGRAM_AURA_2.key) is not None,
            voices=_voice_options(DEEPGRAM_AURA_2.voices),
        ),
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


def _local_tts(model_id: str) -> tts_models.LocalTtsModel:
    model = tts_models.local_model(model_id)
    if model is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That isn't a local voice-memo model.")
    return model


def _model_of(provider_id: str) -> CloudModel:
    return next(model for model in speech_models.CLOUD if model.provider.id == provider_id)


SPEECH_ANSWERS = (
    rpc(
        "speech.get",
        get,
        (
            "Every speech model Atlas can hear the user with, local ones with their downloads"
            " and cloud ones with whether their provider's key is there, and the one chosen,"
            " plus the voice-memo speaking backend and voice. Never a key."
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
            "and/or voice-memo voice. Holds from the next take or memo on."
        ),
    ),
    rpc(
        "speech.tts_choose",
        tts_choose,
        (
            "Speak voice memos with the chosen backend (`kokoro-82m-onnx`, `tts-server`, or"
            " `deepgram-aura-2`)."
        ),
    ),
    rpc(
        "speech.tts_download",
        tts_download,
        (
            "Start downloading the built-in local voice-memo TTS model in the background;"
            " speech.get reports its progress."
        ),
    ),
    rpc(
        "speech.tts_cancel",
        tts_cancel,
        "Stop an in-progress local voice-memo TTS download.",
    ),
    rpc(
        "speech.tts_delete",
        tts_delete,
        "Delete the downloaded local voice-memo TTS weights from this computer.",
    ),
    rpc(
        "speech.tts_save_server",
        tts_save_server,
        (
            "Verify an OpenAI-compatible local TTS server (such as Voicebox or Qwen3-TTS)"
            " with a short probe and save it as the active voice-memo engine."
        ),
    ),
    rpc(
        "speech.tts_remove_server",
        tts_remove_server,
        "Disconnect the configured local TTS server and remove any saved server API key.",
    ),
)
