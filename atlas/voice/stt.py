"""SpeechToText interface: stream audio in, partial and final text out."""

import re
from collections.abc import Awaitable, Callable
from typing import Protocol

from atlas.listened import Listening

OnPartial = Callable[[str], Awaitable[None]]
# How far into the take, in ms, the engine has heard with no words in it yet and, when the second
# is True, no voice its detector found still to make out; False when no detector judged it.
OnChecked = Callable[[int, bool], Awaitable[None]]

FINISH_WITHIN = 30.0
"""The seconds a take's `finish` may take: past them it gives up on the take's text."""

FILLER = "u+h+|u+m+|h+m+|m+|a+h+|e+r+m?|o+h+"
"""A word that is only filler, any case: "Uh", "Um", "Hmm", "Mm", "Ah", "Er", "Oh". The local
model hears a loud click as one of them; alone they are no words."""


def spoken(text: str) -> bool:
    """Whether `text` has a word in it, not only filler."""
    return any(
        word and not re.fullmatch(FILLER, word, re.IGNORECASE)
        for word in re.split(r"[^\w']+", text)
    )


class SpeechToTextUnavailable(Exception):
    """The speech-to-text service could not be reached or refused the stream."""


class SpeechKeyRefused(SpeechToTextUnavailable):
    """The cloud speech service refused the user's key, or there is none; Settings › Speech fixes
    it."""


class SpeechToTextPreparing(SpeechToTextUnavailable):
    """The local model that hears the take is still downloading: worth trying again soon."""


class SpeechToTextDownloadFailed(SpeechToTextUnavailable):
    """The local model's last download try failed (no connection, a host down); the next waits."""


class SpeechToTextBroken(SpeechToTextUnavailable):
    """The local model's download came out wrong and had its extra try: tried again later."""


class SpeechToTextUnsupported(SpeechToTextUnavailable):
    """The local model has no native runtime on this computer; a cloud speech key is needed."""


class SpeechStream(Protocol):
    """One take's live stream: 16 kHz mono PCM16 in, text out."""

    async def send(self, audio: bytes) -> None: ...

    async def finish(self) -> str:
        """Flush the stream and return the whole take's text within `FINISH_WITHIN` seconds.
        Raises SpeechToTextUnavailable when it can't give the whole take's text (a part heard
        on this computer stalled or failed)."""
        ...

    async def close(self) -> None:
        """Drop the stream without waiting for text."""
        ...


class SpeechToText(Protocol):
    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        on_checked: OnChecked | None = None,
        kind: Listening = "dictation",
        take_id: str | None = None,
    ) -> SpeechStream:
        """Connect a stream; `on_partial` hears the take's running text as it changes, and
        `on_checked`, from a stream that hears the take on this computer, how far it has heard
        with nothing to make out while no words came. `kind` and `take_id` name the take in the
        line it leaves as it ends.

        Raises SpeechToTextUnavailable when the service can't be reached, SpeechToTextPreparing
        while the model is still downloading.
        """
        ...
