"""A scripted SpeechToText: hears whatever the test says it heard and records what it was sent."""

from dataclasses import dataclass, field

from atlas.listened import Listening
from atlas.voice.stt import (
    OnChecked,
    OnPartial,
    SpeechToTextBroken,
    SpeechToTextDownloadFailed,
    SpeechToTextUnavailable,
)


@dataclass
class ScriptedStream:
    text: str
    partials: list[str]
    on_partial: OnPartial | None
    audio: list[bytes] = field(default_factory=list[bytes])
    finished: bool = False
    closed: bool = False

    async def send(self, audio: bytes) -> None:
        self.audio.append(audio)
        if self.on_partial and len(self.audio) <= len(self.partials):
            await self.on_partial(self.partials[len(self.audio) - 1])

    async def finish(self) -> str:
        self.finished = True
        return self.text

    async def close(self) -> None:
        self.closed = True


@dataclass
class ScriptedSpeechToText:
    """Each stream finishes with `text`; the n-th audio chunk triggers the n-th of `partials`."""

    text: str = ""
    partials: list[str] = field(default_factory=list[str])
    unavailable: bool = False
    broken: bool = False
    download_failed: bool = False
    streams: list[ScriptedStream] = field(default_factory=list[ScriptedStream])
    # Each take's kind and id, as it was opened.
    opened: list[tuple[Listening, str | None]] = field(
        default_factory=list[tuple[Listening, str | None]]
    )

    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        on_checked: OnChecked | None = None,
        kind: Listening = "dictation",
        take_id: str | None = None,
    ) -> ScriptedStream:
        self.opened.append((kind, take_id))
        if self.unavailable:
            raise SpeechToTextUnavailable("scripted outage")
        if self.broken:
            raise SpeechToTextBroken("scripted wrong copy")
        if self.download_failed:
            raise SpeechToTextDownloadFailed("scripted download cut")
        stream = ScriptedStream(self.text, self.partials, on_partial)
        self.streams.append(stream)
        return stream
