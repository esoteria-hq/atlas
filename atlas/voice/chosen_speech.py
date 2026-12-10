"""Speech heard by the model the user chose in Settings › Speech (`config_voice.speech_model`,
and `config_voice.meeting_speech_model` for meetings so a Deepgram key alone keeps meetings on
this computer), read again as each take, file or meeting starts, so a new choice holds from the
next one with no restart: a local model on this computer (`voice.local_stt`,
`voice.local_meeting_stt`), Deepgram (`voice.deepgram_stt`, `integrations.deepgram`,
`voice.meeting_stt`) or another cloud service (`voice.cloud_stt`)."""

import sqlite3
from collections.abc import AsyncIterable, Callable, Sequence
from datetime import datetime
from pathlib import Path

from atlas import speech_models
from atlas.config_voice import meeting_speech_model, speech_model
from atlas.integrations.deepgram import (
    Deepgram,
    ListenFailed,
    Transcriber,
    Transcript,
    deepgram_from_config,
)
from atlas.listened import Listening
from atlas.local_models import LocalModels
from atlas.speech_models import (
    SPEAKER_LABELS,
    LocalModel,
    SpeechModel,
)
from atlas.voice import deepgram_stt, speech_keys
from atlas.voice.cloud_stt import CloudFiles, CloudMeetings, CloudStt
from atlas.voice.local_meeting_stt import ParakeetFiles, ParakeetMeetings
from atlas.voice.local_stt import LocalStt
from atlas.voice.meeting_stt import DeepgramMeetings, Json, MeetingTranscriber, MeetingTranscript
from atlas.voice.stt import OnChecked, OnPartial, SpeechStream, SpeechToText
from atlas.voice.vocabulary import UserVocabulary


def _speech_choice(database: sqlite3.Connection | None) -> SpeechModel:
    if not speech_models.runtime_supported():
        return speech_keys.active_speech_model(database)
    return speech_model()


def _meeting_choice(database: sqlite3.Connection | None) -> SpeechModel:
    if not speech_models.runtime_supported():
        return speech_keys.active_meeting_speech_model(database)
    return meeting_speech_model()


def _openai_fallback(
    chosen: SpeechModel, database: sqlite3.Connection | None
) -> Callable[[], str | None] | None:
    if (
        not isinstance(chosen, LocalModel)
        and chosen.provider.id == "openai"
        and database is not None
    ):
        return lambda: speech_keys.openai_key(database)
    return None


class ChosenSpeech:
    """Dictate and Compose's takes."""

    def __init__(
        self,
        models: LocalModels,
        clock: Callable[[], datetime],
        database: sqlite3.Connection | None = None,
    ) -> None:
        self._models = models
        self._clock = clock
        self._database = database
        self._vocabulary = UserVocabulary()

    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        on_checked: OnChecked | None = None,
        kind: Listening = "dictation",
        take_id: str | None = None,
    ) -> SpeechStream:
        return await self._takes(_speech_choice(self._database)).open(
            on_partial, on_checked=on_checked, kind=kind, take_id=take_id
        )

    def _takes(self, chosen: SpeechModel) -> SpeechToText:
        if isinstance(chosen, LocalModel):
            return LocalStt(chosen, self._models, self._clock)
        if chosen.provider.id == "deepgram":
            return deepgram_stt.from_config(chosen.model, vocabulary=self._vocabulary)
        return CloudStt(chosen, fallback_key=_openai_fallback(chosen, self._database))


class ChosenFiles:
    """A recording or video the user sent in chat. One `ParakeetFiles` per local model, so its
    files are heard one at a time."""

    def __init__(self, models: LocalModels, database: sqlite3.Connection | None = None) -> None:
        self._models = models
        self._database = database
        self._local: dict[str, ParakeetFiles] = {}

    async def transcribe(
        self, audio: AsyncIterable[bytes], media_type: str, *, about: str | None = None
    ) -> Transcript:
        return await self._files(_speech_choice(self._database)).transcribe(
            audio, media_type, about=about
        )

    def _files(self, chosen: SpeechModel) -> Transcriber:
        if isinstance(chosen, LocalModel):
            return self._local.setdefault(chosen.id, ParakeetFiles(chosen, self._models))
        if chosen.provider.id == "deepgram":
            deepgram = deepgram_from_config(chosen.model)
            if deepgram is None and (key := speech_keys.deepgram_key()):
                deepgram = Deepgram(key, model=chosen.model)
            if deepgram is None:
                raise ListenFailed(
                    "Atlas couldn't hear this recording: the user chose Deepgram in Settings ›"
                    " Models and there is no Deepgram key. Tell them to add it there."
                )
            return deepgram
        return CloudFiles(chosen, fallback_key=_openai_fallback(chosen, self._database))


class ChosenMeetings:
    """A meeting's recording, with Nemotron's speaker labels when a local model hears it."""

    def __init__(self, models: LocalModels, database: sqlite3.Connection | None = None) -> None:
        self._models = models
        self._database = database
        self._local: dict[str, ParakeetMeetings] = {}

    async def transcribe(
        self,
        audio: Path,
        speakers: list[Json],
        asides: list[Json],
        *,
        keyterms: Sequence[str] = (),
    ) -> MeetingTranscript:
        return await self.transcriber().transcribe(audio, speakers, asides, keyterms=keyterms)

    def transcriber(self) -> MeetingTranscriber:
        chosen = _meeting_choice(self._database)
        if isinstance(chosen, LocalModel):
            model = chosen
            return self._local.setdefault(
                model.id,
                ParakeetMeetings(model, lambda: self._models.fetch(model, SPEAKER_LABELS)),
            )
        if chosen.provider.id == "deepgram":
            return DeepgramMeetings()
        return CloudMeetings(chosen, fallback_key=_openai_fallback(chosen, self._database))
