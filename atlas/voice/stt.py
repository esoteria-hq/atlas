"""SpeechToText interface: stream audio in, partial and final text out."""

from collections.abc import Awaitable, Callable
from typing import Protocol

from atlas.listened import Listening

OnPartial = Callable[[str], Awaitable[None]]


class SpeechToTextUnavailable(Exception):
    """The speech-to-text service could not be reached or refused the stream."""


class SpeechToTextPreparing(SpeechToTextUnavailable):
    """The local model that hears the take is still downloading: worth trying again soon."""


class SpeechStream(Protocol):
    """One take's live stream: 16 kHz mono PCM16 in, text out."""

    async def send(self, audio: bytes) -> None: ...

    async def finish(self) -> str:
        """Flush the stream and return the whole take's text, even if the service stalls."""
        ...

    async def close(self) -> None:
        """Drop the stream without waiting for text."""
        ...


class SpeechToText(Protocol):
    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        kind: Listening = "dictation",
        take_id: str | None = None,
    ) -> SpeechStream:
        """Connect a stream; `on_partial` hears the take's running text as it changes. `kind`
        and `take_id` name the take in the line it leaves as it ends.

        Raises SpeechToTextUnavailable when the service can't be reached, SpeechToTextPreparing
        while the model is still downloading.
        """
        ...
