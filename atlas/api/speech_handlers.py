"""Settings › Voice and keys speech-to-text handlers over /ws."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import speech_models
from atlas.api.contracts.registry_speech import (
    SPEECH_GET,
    SPEECH_REMOVE_DEEPGRAM_KEY,
    SPEECH_SAVE_DEEPGRAM_KEY,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.speech import (
    SpeechGetParams,
    SpeechRemoveDeepgramKeyParams,
    SpeechSaveDeepgramKeyParams,
    SpeechView,
)
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.integrations import tokens
from atlas.voice import speech_keys

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _view(connection: RpcConnection) -> SpeechView:
    db = connection.database
    active = speech_keys.active_speech_model(db)
    return SpeechView(
        active_id=active.id,
        active_name=active.name,
        local_supported=speech_models.runtime_supported(),
        deepgram_source=speech_keys.deepgram_source(),
        openai_available=speech_keys.openai_key(db) is not None,
    )


async def _get(connection: RpcConnection, _params: SpeechGetParams) -> SpeechView:
    return _view(connection)


async def _save_deepgram_key(
    connection: RpcConnection, params: SpeechSaveDeepgramKeyParams
) -> SpeechView:
    try:
        speech_keys.save_deepgram_key(params.key.get_secret_value())
    except (OSError, tokens.CredentialsShut) as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from None
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    return _view(connection)


async def _remove_deepgram_key(
    connection: RpcConnection, _params: SpeechRemoveDeepgramKeyParams
) -> SpeechView:
    try:
        speech_keys.remove_deepgram_key()
    except (OSError, tokens.CredentialsShut) as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from None
    return _view(connection)


SPEECH_ANSWERS = (
    answered_by(SPEECH_GET, _get),
    answered_by(SPEECH_SAVE_DEEPGRAM_KEY, _save_deepgram_key),
    answered_by(SPEECH_REMOVE_DEEPGRAM_KEY, _remove_deepgram_key),
)
