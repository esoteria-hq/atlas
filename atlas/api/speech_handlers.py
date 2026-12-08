"""Settings › Voice and keys over /ws: read speech model state and seal/remove a Deepgram key."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from atlas import paths, speech_models
from atlas.api.contracts.registry_speech import (
    SPEECH_GET,
    SPEECH_REMOVE_KEY,
    SPEECH_SAVE_KEY,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.speech import (
    LocalSpeechState,
    SpeechGetParams,
    SpeechRemoveKeyParams,
    SpeechSaveKeyParams,
    SpeechSettingsView,
)
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.integrations import speech_keys, tokens
from atlas.local_models import LocalModels

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _view(connection: RpcConnection) -> SpeechSettingsView:
    hosted = paths.ROUTE_BROKER_SOCKET.exists()
    models = connection.accounts.speech_downloads or LocalModels()
    local_state = cast(LocalSpeechState, models.state(speech_models.PARAKEET_V3))
    return SpeechSettingsView(
        hosted=hosted,
        model=speech_keys.effective_speech_model().id,
        deepgram_key_set=speech_keys.deepgram_key() is not None,
        local_supported=local_state != "unsupported",
        local_state=local_state,
    )


async def get(connection: RpcConnection, _: SpeechGetParams) -> SpeechSettingsView:
    return _view(connection)


async def save_key(connection: RpcConnection, params: SpeechSaveKeyParams) -> SpeechSettingsView:
    try:
        speech_keys.save_deepgram_key(params.key.get_secret_value())
    except (ValueError, tokens.CredentialsShut) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    return _view(connection)


async def remove_key(connection: RpcConnection, _: SpeechRemoveKeyParams) -> SpeechSettingsView:
    speech_keys.remove_deepgram_key()
    return _view(connection)


SPEECH_ANSWERS = (
    answered_by(SPEECH_GET, get),
    answered_by(SPEECH_SAVE_KEY, save_key),
    answered_by(SPEECH_REMOVE_KEY, remove_key),
)
