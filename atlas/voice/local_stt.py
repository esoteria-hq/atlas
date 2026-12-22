"""SpeechToText on this computer: the chosen local model run through the pinned runtime, so the
user's speech never leaves it, hearing only the voice the voice detector finds in the take. Each
take, opened or not, leaves one line (`listened.log_listened`)."""

import logging
import tempfile
import wave
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import NoReturn

import numpy as np
from websockets.exceptions import WebSocketException

from atlas import speech_models
from atlas.config_voice import explicit_speech_model, voice_keyterms, voice_language
from atlas.listened import Listened, Listening, log_listened
from atlas.local_models import Installed, LocalModels, on_disk
from atlas.speech_models import VOICE_DETECTOR, LocalModel, LocalSpeechModel
from atlas.voice import local_realtime, local_server, voice_detector
from atlas.voice.stt import (
    FINISH_WITHIN,
    OnChecked,
    OnPartial,
    SpeechStream,
    SpeechToTextBroken,
    SpeechToTextDownloadFailed,
    SpeechToTextPreparing,
    SpeechToTextUnavailable,
    SpeechToTextUnsupported,
)
from atlas.voice.whole_takes import A_SECOND, WholeTakeStream

logger = logging.getLogger(__name__)

_FRAME = A_SECOND // 20
# Quieter than -60 dBFS for over a second holds no word. Handed such quiet after words in one run,
# the model makes words up ("Please, you can see that we'll see."), so it hears it as a pause.
_QUIET = 32
_LONGEST_QUIET = A_SECOND
_PAUSE = A_SECOND // 2


class LocalStt:
    def __init__(
        self, model: LocalModel, models: LocalModels, clock: Callable[[], datetime]
    ) -> None:
        self._models = models
        self._model = model
        self._clock = clock

    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        on_checked: OnChecked | None = None,
        kind: Listening = "dictation",
        take_id: str | None = None,
    ) -> SpeechStream:
        """The take, opened at once when the model is on disk, with the voice detector when it is
        there and loads (otherwise heard whole, and a missing detector asked for). Streaming-capable
        models (Nemotron) stream natively over `nemo-speech serve`'s realtime WebSocket; offline
        models (Parakeet) or CLI-only runtimes use `WholeTakeStream`. When the automatic default
        model is not yet downloaded but another local speech model is already on disk, this take
        uses that installed model while triggering the default's download in the background."""
        resolved = self._resolve_installed()
        if resolved is not None:
            model, installed = resolved
            voices = voice_detector.Voices(self._detector(installed))
            language = voice_language()
            realtime = await self._open_realtime(
                installed,
                model,
                local_realtime.RealtimeConfig(
                    by=model.name,
                    on_partial=on_partial,
                    voices=voices,
                    on_checked=on_checked,
                    kind=kind,
                    take_id=take_id,
                    language=language,
                    keyterms=voice_keyterms(),
                ),
            )
            if realtime is not None:
                return realtime

            async def hear(pcm: bytes) -> str:
                return await _transcribe(
                    installed, model, _with_short_pauses(pcm), language=language
                )

            return WholeTakeStream(
                hear,
                on_partial,
                by=model.name,
                sent=False,
                kind=kind,
                take_id=take_id,
                voices=voices,
                on_checked=on_checked,
                finish_within=FINISH_WITHIN,
                speculate=True,
            )
        self._raise_unavailable(kind, take_id)

    def _resolve_installed(self) -> tuple[LocalModel, Installed] | None:
        model = self._model
        if (installed := on_disk(model)) is not None:
            return model, installed
        if model != speech_models.DEFAULT or explicit_speech_model() is not None:
            return None
        if self._models.state(model) in ("missing", "failed"):
            self._models.want(model, self._clock().timestamp())
        for fallback in speech_models.LOCAL:
            if fallback != model and (ready := on_disk(fallback)) is not None:
                return fallback, ready
        return None

    async def _open_realtime(
        self,
        installed: Installed,
        model: LocalModel,
        config: local_realtime.RealtimeConfig,
    ) -> local_realtime.LocalRealtimeStream | None:
        if not (isinstance(model, LocalSpeechModel) and model.streaming):
            return None
        realtime_url = await local_server.default_server().realtime_url(installed, model)
        if realtime_url is None:
            return None
        try:
            return await local_realtime.open_realtime(realtime_url, config)
        except (
            local_realtime.StreamingUnsupported,
            OSError,
            TimeoutError,
            WebSocketException,
        ) as error:
            logger.info(
                "Local realtime streaming unavailable for %s (%s); using whole-take",
                model.name,
                type(error).__name__,
            )
            return None

    def _raise_unavailable(self, kind: Listening, take_id: str | None) -> NoReturn:
        state = self._models.state(self._model)
        now = self._clock().timestamp()
        asked = state in ("missing", "failed") and self._models.want(self._model, now)
        log_listened(
            Listened(
                self._model.name, kind, take_id, 0.0, 0, 0.0, f"not ready: model {state}", True, 0
            )
        )
        if state == "downloading" or asked:
            raise SpeechToTextPreparing(f"{self._model.name} is still downloading")
        if self._models.broken(self._model, now):
            raise SpeechToTextBroken(f"{self._model.name} downloaded wrong; tried again later")
        if state == "failed":
            raise SpeechToTextDownloadFailed(
                f"{self._model.name} didn't download; tried again soon"
            )
        if state == "unsupported":
            raise SpeechToTextUnsupported(f"{self._model.name} has no runtime on this computer")
        raise SpeechToTextUnavailable(f"{self._model.name} is {state}")

    def _detector(self, installed: Installed) -> voice_detector.VoiceDetector | None:
        """A take's voice detector, or None while its file is missing (asked for, so the engine's
        next look fetches it), downloading or won't load."""
        if on_disk(VOICE_DETECTOR) is None:
            if self._models.state(VOICE_DETECTOR) in ("missing", "failed"):
                self._models.want(VOICE_DETECTOR, self._clock().timestamp())
            return None
        model = _loaded(installed)
        return voice_detector.VoiceDetector(model) if model is not None else None


async def warm_up(model: LocalModel) -> None:
    installed = on_disk(model)
    if installed is not None:
        if on_disk(VOICE_DETECTOR) is not None:
            _loaded(installed)
        if not await local_server.default_server().ensure(installed, model):
            await _transcribe_cli(installed, model, bytes(A_SECOND // 2))


def installed_voice_detector() -> voice_detector.VoiceDetector | None:
    """A take's voice detector when its weights are already on disk, never starting a download."""
    installed = on_disk(VOICE_DETECTOR)
    if installed is None:
        return None
    model = _loaded(installed)
    return voice_detector.VoiceDetector(model) if model is not None else None


async def close() -> None:
    await local_server.default_server().close()


_UNLOADABLE: set[str] = set()


def _loaded(installed: Installed) -> voice_detector.Model | None:
    """The voice detector's model, or None when it won't load (a file of the right size that
    isn't the model, or ONNX Runtime failing), said in the log once per reason."""
    try:
        return voice_detector.session_at(installed.weights(VOICE_DETECTOR))
    except Exception as error:  # noqa: BLE001 - ONNX Runtime raises its own, unexported errors
        reason = f"{type(error).__name__}: {error}"
        if reason not in _UNLOADABLE:
            _UNLOADABLE.add(reason)
            logger.warning(
                "The voice detector won't load (%s); takes are heard without it", reason[:300]
            )
        return None


async def _transcribe(
    installed: Installed, model: LocalModel, pcm: bytes, *, language: str | None = None
) -> str:
    heard = await local_server.default_server().transcribe(installed, model, pcm, language=language)
    if heard is not None:
        return heard
    return await _transcribe_cli(installed, model, pcm, language=language)


async def _transcribe_cli(
    installed: Installed, model: LocalModel, pcm: bytes, *, language: str | None = None
) -> str:
    with tempfile.TemporaryDirectory(prefix="atlas-take-") as folder:
        take, text = Path(folder) / "take.wav", Path(folder) / "take.txt"
        with wave.open(str(take), "wb") as audio:
            audio.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
            audio.writeframes(pcm)
        language_args = ("--language", language) if language else ()
        await installed.run(
            "transcribe",
            str(take),
            "--model",
            str(installed.weights(model)),
            "--device",
            installed.device,
            *language_args,
            "--no-warmup",
            "-o",
            str(text),
        )
        return text.read_text().strip()


def _with_short_pauses(pcm: bytes) -> bytes:
    """`pcm` with each stretch of quiet longer than `_LONGEST_QUIET` cut to `_PAUSE`."""
    samples = np.frombuffer(pcm, dtype=np.int16)
    frame = _FRAME // 2
    frames = len(samples) // frame
    whole = samples[: frames * frame].reshape(-1, frame).astype(np.float32)
    loud = np.sqrt((whole**2).mean(axis=1)) >= _QUIET
    keep = np.ones(len(samples), dtype=bool)
    quiet_from: int | None = None
    for at in range(frames + 1):
        if at < frames and not loud[at]:
            quiet_from = at if quiet_from is None else quiet_from
            continue
        if quiet_from is not None and (at - quiet_from) * _FRAME > _LONGEST_QUIET:
            keep[quiet_from * frame + _PAUSE // 4 : at * frame - _PAUSE // 4] = False
        quiet_from = None
    return samples[keep].tobytes()
