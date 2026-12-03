"""Batch transcription of stereo meetings through Deepgram's batch client
(`atlas.integrations.deepgram`), speaker bleed first cancelled from the mic
(`atlas.voice.bleed`), listening for the meeting's own names, optionally relabeled by a Mac
speaker timeline. The transcript says whether the mic heard the speakers, so the meeting's page
can suggest headphones next time."""

import asyncio
import logging
from bisect import bisect_left, bisect_right
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx

from atlas import config
from atlas.integrations.deepgram import KEY_NAME, SENTENCE_ENDS, TURN_SECONDS, Deepgram
from atlas.voice.bleed import cancel_bleed
from atlas.voice.deepgram_stt import within_limits

logger = logging.getLogger(__name__)

type Json = dict[str, Any]

# A silence this long, in seconds, ends a voice's line.
_PAUSE = 0.8
# Far below Deepgram's 100: on a 34-minute call, 26 keyterms or more made Nova-3 drop minutes of
# speech in every run, while 14 or fewer heard it exactly as with none (ESO-218).
MOST_MEETING_KEYTERMS = 12


@dataclass(frozen=True)
class MeetingTranscript:
    turns: list[Json]
    # The mic heard the far end coming back through the user's speakers (GLOSSARY, Speaker bleed).
    speaker_bleed: bool = False


class MeetingTranscriber(Protocol):
    async def transcribe(
        self,
        audio: Path,
        speakers: list[Json],
        asides: list[Json],
        *,
        keyterms: Sequence[str] = (),
    ) -> MeetingTranscript:
        """The recording's turns, listening for `keyterms` (the names said in it, most likely
        first)."""
        ...


class DeepgramMeetings:
    """Stereo AAC: system audio on channel zero, microphone on channel one. Deepgram hears it with
    speaker bleed cancelled from the mic, or as it was when that fails, listening for the first
    `MOST_MEETING_KEYTERMS` of its names."""

    def __init__(self, key: str | None = None, http: httpx.AsyncClient | None = None) -> None:
        self._key = key
        self._http = http

    async def transcribe(
        self,
        audio: Path,
        speakers: list[Json],
        asides: list[Json],
        *,
        keyterms: Sequence[str] = (),
    ) -> MeetingTranscript:
        key = self._key or config.secret(KEY_NAME)
        if not key:
            raise ValueError("Meeting transcription needs the server's Deepgram key.")
        cleaned = audio.with_name(f"{audio.name}.cleaned.flac")
        late: float | None = None
        try:
            try:
                late = await asyncio.to_thread(cancel_bleed, audio, cleaned)
                heard, media_type = cleaned, "audio/flac"
            except Exception:
                logger.exception(
                    "Cancelling speaker bleed failed for %s; heard as recorded", audio.name
                )
                heard, media_type = audio, "audio/mp4"
            body = await Deepgram(key, self._http).listen(
                _audio(heard),
                media_type,
                multichannel=True,
                keyterms=within_limits(keyterms, most=MOST_MEETING_KEYTERMS),
                kind="meeting",
                about=audio.stem,
            )
        finally:
            cleaned.unlink(missing_ok=True)
        turns = await asyncio.to_thread(turns_from, body, speakers, asides)
        return MeetingTranscript(turns, speaker_bleed=late is not None)


async def _audio(path: Path) -> AsyncIterator[bytes]:
    with path.open("rb") as file:
        while chunk := file.read(256 * 1024):
            yield chunk


def turns_from(body: Json, speakers: list[Json], asides: list[Json] | None = None) -> list[Json]:
    channels: list[Json] = body.get("results", {}).get("channels", [])
    words: list[Json] = []
    for channel, result in enumerate(channels):
        alternatives = result.get("alternatives", [])
        if alternatives:
            words.extend({**w, "channel": channel} for w in alternatives[0].get("words", []))
    return turns_from_words(words, speakers, asides or [])


def turns_from_words(words: list[Json], speakers: list[Json], asides: list[Json]) -> list[Json]:
    """Keep whole speaker turns in start order, leaving out echoes and words said to Atlas."""
    far = [w for w in words if w["channel"] == 0]
    mic = [w for w in words if w["channel"] == 1]
    mic_counts: dict[int, int] = {}
    for w in mic:
        speaker = w.get("speaker")
        if isinstance(speaker, int) and not isinstance(speaker, bool) and speaker >= 0:
            mic_counts[speaker] = mic_counts.get(speaker, 0) + 1
    room = (
        room_audio(len(far), len(mic))
        and sum(count >= 20 and count >= len(mic) * 0.1 for count in mic_counts.values()) >= 2
    )
    clean: list[Json] = []
    echoed = _echo_positions(mic, far)
    for i, w in enumerate(mic):
        if i not in echoed and not _within(w, asides):
            clean.append(w)
    clean.extend(far)
    clean.sort(key=lambda w: (float(w["start"]), w["channel"]))
    out: list[Json] = []
    timeline = _timeline(speakers)
    room_offset = (
        max(
            (int(t["speaker"]) for t in speakers),
            default=max((int(w.get("speaker", 0)) for w in far), default=-1),
        )
        + 1
    )
    # Each voice's line still being said, and when its last word ended: another voice talking over
    # it never cuts it, so crosstalk reads as whole lines in the order they began.
    open_lines: dict[str, tuple[Json, float]] = {}
    for w in clean:
        label = _speaker(w, timeline, room, room_offset)
        text = str(w.get("punctuated_word") or w.get("word", ""))
        at = float(w["start"])
        line, end = open_lines.get(label, (None, -1.0))
        if line is not None and at - end < _PAUSE and not _finished(line, end):
            line["text"] += " " + text
        else:
            line = {"at_sec": at, "speaker": label, "text": text}
            out.append(line)
        open_lines[label] = (line, float(w.get("end", at)))
    return out


def room_audio(far_words: int, mic_words: int) -> bool:
    """The system channel has too little speech to account for a remote meeting."""
    return far_words <= max(10, mic_words * 0.05)


def assign_speakers(words: list[Json], speakers: list[Json]) -> None:
    """Label words whose timing identifies one speaker in the channel's timeline."""
    timeline = _timeline(speakers)
    for word in words:
        speaker = _speaker_at(word, timeline)
        if speaker is not None:
            word["speaker"] = speaker


def _finished(line: Json, end: float) -> bool:
    return end - float(line["at_sec"]) >= TURN_SECONDS and str(line["text"]).endswith(SENTENCE_ENDS)


def _timeline(speakers: list[Json]) -> list[tuple[list[float], list[Json]]]:
    groups: dict[int, list[Json]] = {}
    for turn in speakers:
        groups.setdefault(int(turn["speaker"]), []).append(turn)
    result: list[tuple[list[float], list[Json]]] = []
    for turns in groups.values():
        turns.sort(key=lambda t: t["start"])
        merged: list[Json] = []
        for turn in turns:
            if merged and turn["start"] <= merged[-1]["end"]:
                merged[-1]["end"] = max(merged[-1]["end"], turn["end"])
            else:
                merged.append(dict(turn))
        result.append(([float(t["start"]) for t in merged], merged))
    return result


def _speaker(
    word: Json, timeline: list[tuple[list[float], list[Json]]], room: bool, room_offset: int
) -> str:
    if word["channel"] == 1 and not room:
        return "You"
    if word["channel"] == 0 and timeline:
        on_timeline = _speaker_at(word, timeline)
        return "Unknown speaker" if on_timeline is None else f"Speaker {on_timeline + 1}"
    speaker = word.get("speaker")
    if not isinstance(speaker, int) or isinstance(speaker, bool) or speaker < 0:
        return "Unknown speaker"
    offset = room_offset if word["channel"] == 1 else 0
    return f"Speaker {offset + speaker + 1}"


def _speaker_at(word: Json, timeline: list[tuple[list[float], list[Json]]]) -> int | None:
    start, end = float(word["start"]), float(word.get("end", word["start"]))
    candidates: list[Json] = []
    for starts, turns in timeline:
        lo, hi = max(0, bisect_left(starts, start) - 1), bisect_right(starts, end) + 1
        candidates.extend(turns[lo:hi])
    supported = {
        int(turn["speaker"])
        for turn in candidates
        if end > start and min(end, turn["end"]) - max(start, turn["start"]) >= (end - start) / 2
    }
    return supported.pop() if len(supported) == 1 else None


# How far around a word or a span its sound reaches the other channel, in seconds.
_REACH = 0.3


def _middle(word: Json) -> float:
    start = float(word["start"])
    return (start + float(word.get("end", start))) / 2


def _within(word: Json, spans: list[Json]) -> bool:
    at = _middle(word)
    return any(float(s["start"]) - _REACH <= at <= float(s["end"]) + _REACH for s in spans)


def _echo_positions(mic: list[Json], far: list[Json]) -> set[int]:
    positions: dict[str, list[float]] = {}
    for word in far:
        positions.setdefault(str(word.get("word", "")).casefold(), []).append(float(word["start"]))
    for starts in positions.values():
        starts.sort()
    matches = [
        bisect_right(
            starts := positions.get(str(w.get("word", "")).casefold(), []), float(w["start"]) + 0.6
        )
        > bisect_left(starts, float(w["start"]) - 0.6)
        for w in mic
    ]
    cut: set[int] = set()
    run: list[int] = []
    for i, matched in enumerate([*matches, False]):
        if matched:
            run.append(i)
        else:
            if len(run) >= 3:
                cut.update(run)
            run = []
    return cut
