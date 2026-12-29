"""SpeechToText on Deepgram Nova-3's streaming v1 Listen socket. Each take, opened or not, leaves
one line as it ends (`listened.log_listened`)."""

import asyncio
import contextlib
import json
import logging
import math
import sqlite3
import subprocess
import time
from collections.abc import Callable, Iterable, Sequence
from typing import Any
from urllib.parse import urlencode

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException
from websockets.frames import CloseCode

from atlas import config, provider_keys
from atlas.listened import Listened, Listening, log_listened
from atlas.voice import speech_keys
from atlas.voice.stt import OnChecked, OnPartial, SpeechKeyRefused, SpeechToTextUnavailable
from atlas.voice.vocabulary import UserVocabulary

LISTEN_URL = "wss://api.deepgram.com/v1/listen"
# Deepgram's keyterm limits (https://developers.deepgram.com/docs/keyterm): 100 terms, 500 tokens.
MOST_KEYTERMS = 100
MOST_KEYTERM_TOKENS = 500
# Deepgram doesn't publish its tokenizer, so a term counts as one token per two characters.
_CHARACTERS_A_TOKEN = 2
# The audio every take sends (`_query`): 16 kHz mono PCM16, two bytes a sample.
PCM16_BYTES_A_SECOND = 32_000

log = logging.getLogger(__name__)


def from_config(
    model: str | None = None, vocabulary: UserVocabulary | None = None
) -> "DeepgramStt":
    """Deepgram as config/models.yaml, the user's `voice:` settings and the key file set it,
    listening for the user's own names too (`vocabulary.UserVocabulary`)."""
    settings = config.speech_to_text()
    return DeepgramStt(
        api_key=provider_keys.value("DEEPGRAM_API_KEY") or speech_keys.deepgram_key() or "",
        model=model or settings.model,
        language=settings.language,
        keyterms=settings.keyterms,
        vocabulary=UserVocabulary() if vocabulary is None else vocabulary,
    )


class DeepgramStt:
    def __init__(
        self,
        *,
        api_key: str,
        model: str = "nova-3",
        language: str = "multi",
        keyterms: tuple[str, ...] = (),
        vocabulary: Callable[[], Sequence[str]] = lambda: (),
        url: str = LISTEN_URL,
        open_timeout: float = 5.0,
        finish_timeout: float = 3.0,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._language = language
        self._keyterms = keyterms
        self._vocabulary = vocabulary
        self._url = url
        self._open_timeout = open_timeout
        self._finish_timeout = finish_timeout

    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        on_checked: OnChecked | None = None,
        kind: Listening = "dictation",
        take_id: str | None = None,
    ) -> "DeepgramStream":
        """The take, opened; Deepgram hears as fast as the user speaks, so says nothing to
        `on_checked`. Whatever keeps it from opening leaves its one line: dropped by its
        caller while connecting (INFO), or why it failed (WARNING)."""
        began = time.monotonic()  # real clock: measures how long a take lasted
        try:
            connection = await self._connected()
        except asyncio.CancelledError:
            _unopened(kind, take_id, began, "cancelled while connecting", failed=False)
            raise
        except SpeechToTextUnavailable as unavailable:
            cause = unavailable.__cause__
            why = f"error {type(cause).__name__}: {cause}" if cause else str(unavailable)
            _unopened(kind, take_id, began, why)
            raise
        except BaseException as error:
            _unopened(kind, take_id, began, f"error {type(error).__name__}")
            raise
        return DeepgramStream(
            connection, on_partial, self._finish_timeout, kind=kind, take_id=take_id
        )

    async def _connected(self) -> ClientConnection:
        if not self._api_key:
            raise SpeechKeyRefused("There is no Deepgram key")
        keyterms = within_limits([*self._keyterms, *await self._users_words()])
        try:
            return await connect(
                f"{self._url}?{self._query(keyterms)}",
                additional_headers={"Authorization": f"Token {self._api_key}"},
                open_timeout=self._open_timeout,
                close_timeout=0.5,
                compression=None,
            )
        except InvalidStatus as refused:
            if refused.response.status_code in (401, 403):
                raise SpeechKeyRefused("Deepgram refused the key.") from refused
            raise SpeechToTextUnavailable(str(refused)) from refused
        except (OSError, TimeoutError, WebSocketException) as error:
            raise SpeechToTextUnavailable(str(error)) from error

    async def _users_words(self) -> Sequence[str]:
        try:
            return await asyncio.to_thread(self._vocabulary)
        except (OSError, sqlite3.Error, subprocess.SubprocessError, ValueError) as error:
            log.warning("dictating without the user's names: %s", type(error).__name__)
            return ()

    def _query(self, keyterms: Sequence[str]) -> str:
        params = [
            ("model", self._model),
            ("encoding", "linear16"),
            ("sample_rate", "16000"),
            ("channels", "1"),
            ("interim_results", "true"),
            ("punctuate", "true"),
            ("smart_format", "true"),
            ("language", self._language),
            # Keeps every take out of Deepgram's model training.
            ("mip_opt_out", "true"),
        ]
        params += [("keyterm", term) for term in keyterms]
        return urlencode(params)


def _unopened(
    kind: Listening, take_id: str | None, began: float, why: str, *, failed: bool = True
) -> None:
    lasted = time.monotonic() - began  # real clock: measures how long a take lasted
    log_listened(Listened("Deepgram", kind, take_id, 0.0, 0, lasted, why, failed, 0, sent=True))


def within_limits(terms: Iterable[str], most: int = MOST_KEYTERMS) -> list[str]:
    """`terms` in order, each once (case aside), as many as Deepgram's limits take and no more
    than `most`: a term that would pass the token limit is left out and shorter ones after it
    still go."""
    kept: list[str] = []
    seen: set[str] = set()
    tokens = 0
    for term in terms:
        term = term.strip()
        cost = math.ceil(len(term) / _CHARACTERS_A_TOKEN)
        if not term or term.casefold() in seen or tokens + cost > MOST_KEYTERM_TOKENS:
            continue
        kept.append(term)
        seen.add(term.casefold())
        tokens += cost
        if len(kept) == most:
            break
    return kept


class DeepgramStream:
    """One live take. However it ends (finished, dropped by its caller, hung up by Deepgram, or
    abandoned until Deepgram hangs up), it leaves one line (`listened.log_listened`)."""

    def __init__(
        self,
        connection: ClientConnection,
        on_partial: OnPartial | None,
        finish_timeout: float,
        *,
        kind: Listening = "dictation",
        take_id: str | None = None,
    ) -> None:
        self._connection = connection
        self._on_partial = on_partial
        self._finish_timeout = finish_timeout
        self._kind: Listening = kind
        self._take_id = take_id
        self._began = time.monotonic()  # real clock: measures how long a take lasted
        self._audio_bytes = 0
        self._attempted_audio_bytes = 0
        self._finishing = False
        self._flushed = False
        self._problem: str | None = None
        self._logged = False
        self._finals: list[str] = []
        self._interim = ""
        self._reader = asyncio.create_task(self._read())

    @property
    def is_closed(self) -> bool:
        return self._reader.done()

    async def send(self, audio: bytes) -> None:
        self._attempted_audio_bytes += len(audio)
        with contextlib.suppress(ConnectionClosed):
            await self._connection.send(audio)
            self._audio_bytes += len(audio)

    async def finish(self) -> str:
        self._finishing = True
        try:
            with contextlib.suppress(ConnectionClosed):
                await self._connection.send('{"type": "CloseStream"}')
            # Deepgram flushes its last results and hangs up; a stalled one mustn't hold the take.
            try:
                await asyncio.wait_for(asyncio.shield(self._reader), self._finish_timeout)
            except TimeoutError:
                self._problem = f"stalled: no close within {self._finish_timeout:g} s of finishing"
        finally:
            await self.close()
        text = self._text()
        failed = self._problem is not None or (
            not self._flushed and self._connection.close_code != CloseCode.NORMAL_CLOSURE
        )
        if failed and self._attempted_audio_bytes > 0 and not text:
            raise SpeechToTextUnavailable(self._problem or f"closed {self._connection.close_code}")
        return text

    def _text(self) -> str:
        return " ".join([*self._finals, self._interim] if self._interim else self._finals)

    async def _read(self) -> None:
        try:
            await self._read_results()
        except ConnectionClosed:
            pass
        except Exception as error:  # noqa: BLE001 - the take keeps what it heard; its line says why
            self._problem = f"error {type(error).__name__}"
            await self._connection.close()
        # The socket closed on its own: a finished take's end, or Deepgram hanging up on it.
        # When Metadata already flushed the take, finish()'s close() logs once closed.
        if not self._flushed:
            self._ended()

    def _ended(self, *, dropped: bool = False) -> None:
        if self._logged:
            return
        self._logged = True
        code = self._connection.close_code
        reason = self._connection.close_reason
        if dropped:
            closed = f"{code}, dropped by Atlas before it finished"
        elif self._flushed and code is None:
            closed = "flushed"
        else:
            closed = f"{code} ({reason})" if reason else f"{code}"
        if self._problem:
            closed = f"{closed}, {self._problem}"
        failed = self._problem is not None or (
            not self._flushed and code != CloseCode.NORMAL_CLOSURE
        )
        log_listened(
            Listened(
                "Deepgram",
                self._kind,
                self._take_id,
                self._audio_bytes / PCM16_BYTES_A_SECOND,
                self._audio_bytes,
                time.monotonic() - self._began,  # real clock: measures how long a take lasted
                closed,
                failed,
                len(self._text().split()),
                sent=True,
            )
        )

    async def _read_results(self) -> None:
        async for message in self._connection:
            frame: dict[str, Any] = json.loads(message)
            frame_type = frame.get("type")
            if frame_type == "Metadata" and self._finishing:
                self._flushed = True
                return
            if frame_type != "Results":
                continue
            transcript = str(frame["channel"]["alternatives"][0]["transcript"]).strip()
            had_interim = bool(self._interim)
            if not frame.get("is_final"):
                self._interim = transcript
            else:
                self._finals += [transcript] if transcript else []
                self._interim = ""
            if self._on_partial and not self._finishing and (transcript or had_interim):
                await self._on_partial(self._text())

    async def close(self) -> None:
        dropped = not self._reader.done() and not self._finishing
        self._reader.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._reader
        await self._connection.close()
        self._ended(dropped=dropped)
