"""The one log line every session of listening to the user leaves as it ends, whoever listened:
Deepgram (its live takes, `voice.deepgram_stt`, and its batch requests, `integrations.deepgram`)
or Parakeet on this computer (`voice.local_stt`'s takes, `voice.local_meeting_stt`'s chat files).
Never its audio or its words."""

import logging
from dataclasses import dataclass
from typing import Literal

from atlas.text_security import redact

logger = logging.getLogger(__name__)

type Listening = Literal["dictation", "compose", "meeting", "file"]
# Who heard the audio: a service it was sent to, or a model on this computer.
type Listener = Literal["Deepgram", "Parakeet"]


@dataclass(frozen=True)
class Listened:
    """How one session of listening went, for its one line (`log_listened`). `audio_seconds` is
    None when no one measured it (a recording Deepgram never answered for); `closed` is how it
    ended (a socket's close code and reason, an HTTP status and Deepgram's reason, how a local
    take finished, or the error); `failed` says it ended badly."""

    by: Listener
    kind: Listening
    about: str | None
    audio_seconds: float | None
    audio_bytes: int
    open_seconds: float
    closed: str
    failed: bool
    words: int


def log_listened(listened: Listened) -> None:
    """The line a listening session leaves as it ends: INFO when it ended well, WARNING when it
    failed or closed abnormally. Listening has no price here, so the line carries its length in
    place of a cost, and says whether the audio left this computer."""
    named = f" {listened.about}" if listened.about else ""
    if listened.kind in ("dictation", "compose") and listened.about:
        named = f" take {listened.about}"
    logger.log(
        logging.WARNING if listened.failed else logging.INFO,
        "%s %s%s %s: %s s of audio %s (%d bytes), open %.1f s, closed %s, %d words returned",
        listened.by,
        listened.kind,
        named,
        "failed" if listened.failed else "ended",
        "?" if listened.audio_seconds is None else f"{listened.audio_seconds:.1f}",
        "sent" if listened.by == "Deepgram" else "heard on this computer",
        listened.audio_bytes,
        listened.open_seconds,
        redact(listened.closed),
        listened.words,
    )
