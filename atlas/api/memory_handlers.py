"""What Atlas knows over /ws: memory.overview and memory.files."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from atlas import config
from atlas.api import memory_briefs
from atlas.api.contracts.memory import (
    AboutFile,
    ArchivedLine,
    BusinessFile,
    DroppedLine,
    DroppedWhy,
    HeardIn,
    HeardLine,
    LearnedFile,
    LearnedFileView,
    LearnedLine,
    MemoryFilesParams,
    MemoryFilesResult,
    MemoryLine,
    MemoryOverviewParams,
    MemoryOverviewResult,
    MemoryPoint,
    MemoryPointKind,
    MemorySource,
    SellingField,
    VoiceFile,
)
from atlas.api.memory_origin import Origins, wrote
from atlas.api.method_answers import rpc
from atlas.memory import archive, daily, heard, log, rep_word, your_voice
from atlas.memory.addressing import as_you
from atlas.memory.evidence import parse as parse_evidence
from atlas.memory.layout import SELLING_LABELS, Line, Target, selling_key, value_of
from atlas.memory.log import MemoryChange
from atlas.memory.sections import PAGE_FILE, PageFile, page_file, point_id, voice_lines
from atlas.memory.store import CHAR_LIMITS, char_count, read_lines
from atlas.store import memory_upkeep as upkeep_records

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_USER_PARTS = ["About you", "Context"]
_MEMORY_PARTS = ["Facts", "How you sell", "Preferences"]
_VOICE_PART = "Your voice"
_KINDS: dict[PageFile, tuple[MemoryPointKind, str]] = {
    "about": ("about", "you"),
    "context": ("context", "you"),
    "preferences": ("preference", "you"),
    "business": ("business", "remembered"),
}
_LEARNED = 50
_DROPPED = 20


@dataclass
class _Memory:
    user: list[Line] | None
    memory: list[Line] | None
    voice: list[str] | None
    voice_at: float | None
    changes: list[MemoryChange] | None
    origins: Origins

    def written(self, target: Target, text: str) -> tuple[MemorySource | None, float | None]:
        change = log.writer_of(self.changes or [], target, text)
        return (None, None) if change is None else (self.origins.of(change).source, change.at)

    def shown(self, file: PageFile) -> list[Line]:
        held = (self.user or []) if file in ("about", "context") else (self.memory or [])
        return [line for line in held if page_file(line) == file]


def _read(connection: RpcConnection) -> _Memory:
    voice_text: str | None
    try:
        voice_text, voice_at = your_voice.text(), your_voice.learned_at()
        voice = voice_lines(voice_text or "")
    except (OSError, UnicodeDecodeError):
        voice, voice_at = None, None
    return _Memory(
        user=read_lines("user"),
        memory=read_lines("memory"),
        voice=voice,
        voice_at=voice_at,
        changes=log.read(),
        origins=Origins(connection.database),
    )


async def overview(connection: RpcConnection, _: MemoryOverviewParams) -> MemoryOverviewResult:
    memory = _read(connection)
    points: list[MemoryPoint] = []
    unavailable: list[str] = []

    def point(line: Line) -> MemoryPoint:
        file = page_file(line)
        kind, group = _KINDS[file]
        source, at = memory.written(line.target, line.text)
        return MemoryPoint(
            id=point_id(file, line.text),
            text=line.text,
            shown=as_you(line.text),
            source=source,
            at=at,
            raw=None,
            kind=kind,
            group=group,  # pyright: ignore[reportArgumentType] - _KINDS holds only the group Literal's values, typed as str
        )

    if memory.user is None:
        unavailable += _USER_PARTS
    else:
        points += [point(line) for file in ("about", "context") for line in memory.shown(file)]
    if memory.memory is None:
        unavailable += _MEMORY_PARTS
    else:
        points += [point(line) for line in memory.shown("preferences")]
    if memory.voice is None:
        unavailable.append(_VOICE_PART)
    else:
        points += [
            MemoryPoint(
                id=point_id("voice", line),
                text=line,
                shown=line,
                group="you",
                kind="style",
                source=None,
                at=memory.voice_at,
                raw=None,
            )
            for line in memory.voice
        ]
    if memory.memory is not None:
        points += [point(line) for line in memory.shown("business")]
        points += _selling_points(memory)
    points += memory_briefs.points(connection.database)
    return MemoryOverviewResult(points=points, unavailable=unavailable)


def _selling(memory: _Memory) -> dict[str, Line]:
    answers = {selling_key(line.text): line for line in memory.shown("selling")}
    return {key: answers[key] for key in SELLING_LABELS if key in answers}


def _selling_points(memory: _Memory) -> list[MemoryPoint]:
    points: list[MemoryPoint] = []
    for key, answer in _selling(memory).items():
        source, at = memory.written("memory", answer.text)
        points.append(
            MemoryPoint(
                id=f"selling:{key}",
                text=answer.text,
                shown=as_you(answer.text),
                group="remembered",
                kind="selling",
                source=source,
                at=at,
                raw=as_you(value_of(answer.text)),
            )
        )
    return points


async def files(connection: RpcConnection, _: MemoryFilesParams) -> MemoryFilesResult:
    memory = _read(connection)

    def lines(file: PageFile) -> list[MemoryLine]:
        out: list[MemoryLine] = []
        for line in memory.shown(file):
            source, at = memory.written(line.target, line.text)
            out.append(MemoryLine(text=line.text, shown=as_you(line.text), source=source, at=at))
        return out

    held = [line.text for line in memory.memory or []]
    rewritten = upkeep_records.checked_at(connection.database)
    return MemoryFilesResult(
        archived=_archived(memory),
        business=None
        if memory.memory is None
        else BusinessFile(
            lines=lines("business"),
            rewritten_at=rewritten,
            next_at=None if rewritten is None else upkeep_records.next_at(connection.database),
            dropped=_dropped(memory.changes or [], held),
        ),
        selling=None
        if memory.memory is None
        else [
            SellingField(key=key, value=value_of(answer.text), shown=as_you(value_of(answer.text)))
            for key, answer in _selling(memory).items()
        ],
        about=None
        if memory.user is None
        else AboutFile(
            lines=lines("about"),
            used=char_count("user", memory.user),
            cap=CHAR_LIMITS["user"],
        ),
        context=None if memory.user is None else lines("context"),
        preferences=None if memory.memory is None else lines("preferences"),
        voice=None
        if memory.voice is None
        else VoiceFile(
            lines=memory.voice,
            learned=[],
            said=[],
            read_from=None,
            read_on=_date(memory.voice_at) if memory.voice else None,
            learned_at=memory.voice_at if memory.voice else None,
        ),
        learned=None
        if memory.changes is None
        else LearnedFileView(lines=_learned(memory), heard=_heard()),
    )


def _archived(memory: _Memory) -> list[ArchivedLine] | None:
    held = archive.read()
    if held is None:
        return None
    lines: list[ArchivedLine] = []
    for each in sorted(held, key=lambda each: each.moved_at, reverse=True):
        source, at = memory.written(each.target, each.line.text)
        lines.append(
            ArchivedLine(
                text=each.line.text,
                shown=as_you(each.line.text),
                file=page_file(each.line),
                source=source,
                at=at,
                moved_at=each.moved_at,
                undo=rep_word.undo_of_archived(each),
            )
        )
    return lines


def _dropped(changes: list[MemoryChange], held: list[str]) -> list[DroppedLine]:
    archived = {each.line.text: each for each in archive.held() if each.target == "memory"}
    dropped: list[DroppedLine] = []
    for change in reversed(changes):
        if change.target != "memory" or change.op not in ("replace", "remove", "archive"):
            continue
        if change.source == "undone":
            continue
        gone = change.was if change.op == "replace" else change.text
        if gone is None or gone in held or any(d.text == gone for d in dropped):
            continue
        if change.op == "archive":
            if gone in archived:
                undo = rep_word.undo_of_archived(archived[gone])
                dropped.append(_dropped_line(gone, "archived", change.at, None, undo))
            continue
        replaced = change.op == "replace"
        by_rep = change.source is not None
        why: DroppedWhy = (
            ("corrected" if by_rep else "updated")
            if replaced
            else ("forgotten" if by_rep else "removed")
        )
        dropped.append(_dropped_line(gone, why, change.at, change.text if replaced else None))
    return dropped[:_DROPPED]


def _dropped_line(
    gone: str, why: DroppedWhy, at: float, to: str | None, undo: str | None = None
) -> DroppedLine:
    return DroppedLine(
        text=gone,
        shown=as_you(gone),
        why=why,
        at=at,
        to=to,
        to_shown=None if to is None else as_you(to),
        undo=undo,
    )


def _learned(memory: _Memory) -> list[LearnedLine]:
    changes = memory.changes or []
    by_learning = {change.learning: change for change in changes if change.learning is not None}
    learned: list[LearnedLine] = []
    for learning in daily.recent(_LEARNED, statuses=("you_said", "kept", "handed_to_rolodex")):
        change = by_learning.get(learning.id)
        origin = (
            memory.origins.of(change) if change is not None else memory.origins.of_learned(learning)
        )
        learned.append(
            LearnedLine(
                key=learning.id,
                text=learning.learning,
                shown=as_you(learning.learning),
                file=_file_of_learning(memory, learning.id),
                source=origin.source,
                reader=origin.reader,
                at=learning.said.at.timestamp(),
                said=learning.said.words,
            )
        )
    for change in reversed(changes):
        if not wrote(change) or change.learning is not None:
            continue
        origin = memory.origins.of(change)
        learned.append(
            LearnedLine(
                key=change.id,
                text=change.text,
                shown=as_you(change.text),
                file=_file_of(memory, change),
                source=origin.source,
                reader=origin.reader,
                at=change.at,
                said=None,
            )
        )
    return sorted(learned, key=lambda line: -line.at)[:_LEARNED]


def _heard() -> list[HeardLine]:
    return [
        HeardLine(
            key=learning.id,
            text=learning.learning,
            shown=as_you(learning.learning),
            file=PAGE_FILE[learning.section],
            said=learning.said.words,
            heard_in=_HEARD_IN.get(learning.said.where, "atlas_work"),
            heard_from=learning.said.heard_from,
            at=learning.said.at.timestamp(),
        )
        for learning in heard.waiting(_LEARNED)
    ]


_HEARD_IN: dict[str, HeardIn] = {
    "email": "email",
    "slack": "slack",
    "message": "message",
    "atlas_work": "atlas_work",
    "mac_files": "mac_files",
}


def _file_of_learning(memory: _Memory, learning: str) -> LearnedFile | None:
    for line in [*(memory.user or []), *(memory.memory or [])]:
        evidence = parse_evidence(line.evidence)
        if evidence is not None and evidence.learning == learning:
            return None if page_file(line) == "selling" else page_file(line)  # pyright: ignore[reportReturnType] - "selling" is the one PageFile that isn't a LearnedFile, ruled out here
    return None


def _file_of(memory: _Memory, change: MemoryChange) -> LearnedFile | None:
    target, text = log.reads_now(memory.changes or [], change)
    held = memory.user if target == "user" else memory.memory
    line = next((line for line in held or [] if line.text == text), None)
    if line is None or page_file(line) == "selling":
        return None
    return page_file(line)  # pyright: ignore[reportReturnType] - "selling" is ruled out above; pyright can't narrow a call's result


def _date(at: float | None) -> str | None:
    if at is None:
        return None
    return datetime.fromtimestamp(at, config.rep_timezone() or UTC).date().isoformat()


MEMORY_ANSWERS = (
    rpc(
        "memory.overview",
        overview,
        (
            "What Atlas keeps in mind: About you and what it remembers, each with where it came"
            " from."
        ),
    ),
    rpc(
        "memory.files",
        files,
        (
            "Every memory file line by line: About you, Context, Facts, How you sell,"
            " Preferences, Your voice and Recently learned."
        ),
    ),
)
