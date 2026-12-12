"""A Canvas's live sources at work: each source's value and the read of its connector sources.

See docs/adr/2026-11-02-live-canvas-sources-only-read.md."""

import asyncio
import hashlib
import json
import sqlite3
from collections.abc import Awaitable, Callable

from atlas.api.contracts.canvases import CanvasLiveConsent, CanvasSourceView
from atlas.store import canvas_values
from atlas.store.connections import PROVIDER_NAMES
from atlas.tools import canvas_sources, registry
from atlas.tools.canvas_sources import Json, Source

# The least time between two reads of one Canvas's connectors.
REFRESH_EVERY = 2.0
# The longest one source's read may take.
READ_SECONDS = 30.0

_KIND_NAMES: dict[str, str] = {
    "mail": "Email",
    "calendar": "Calendar",
    "drive": "Drive",
    "crm": "CRM",
    "finance": "Finance",
    "contacts": "Contacts",
    "tasks": "Tasks",
    "meet": "Meet",
    "forms": "Forms",
    "files": "Files",
    "teams": "Teams",
    "repositories": "GitHub",
}

# Runs one connector read: the tool, its arguments; its answer as the tool gave it.
type Read = Callable[[str, dict[str, Json]], Awaitable[str]]


def _connector_name(tool: str) -> str | None:
    """Human display name for the connector `tool` reads through."""
    needs = registry.needs_of(tool)
    if not isinstance(needs, registry.Account):
        return None
    if needs.provider:
        return PROVIDER_NAMES.get(needs.provider, needs.provider.replace("_", " ").title())
    if needs.kind:
        return (
            PROVIDER_NAMES.get(needs.kind)
            or _KIND_NAMES.get(needs.kind)
            or needs.kind.replace("_", " ").title()
        )
    return None


def sources_digest(sources: list[Source]) -> str | None:
    """Canonical SHA-256 of connector sources' (id, tool, arguments), excluding snapshots."""
    live = [
        (source.id, source.tool, source.arguments or {})
        for source in sources
        if source.kind == "connector" and source.tool
    ]
    if not live:
        return None
    live.sort(key=lambda item: item[0])
    encoded = json.dumps(live, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def consent_state(
    database: sqlite3.Connection, canvas_id: str, sources: list[Source]
) -> CanvasLiveConsent:
    """Whether `canvas_id` has consent for its current connector sources."""
    digest = sources_digest(sources)
    if digest is None:
        return "none"
    approved = canvas_values.approved_digest(database, canvas_id)
    if approved is None:
        return "needed"
    return "allowed" if approved == digest else "changed"


def views(
    database: sqlite3.Connection, canvas_id: str, sources: list[Source]
) -> list[CanvasSourceView]:
    """Each declared source's value as the Canvas draws it, in the block's order."""
    kept = canvas_values.kept(database, canvas_id)
    shown: list[CanvasSourceView] = []
    for source in sources:
        held = kept.get(source.id)
        if held is not None and held.declared != canvas_sources.declaration(source):
            held = None
        came = held.as_of if held and held.as_of > 0 else None
        shown.append(
            CanvasSourceView(
                id=source.id,
                kind=source.kind,
                value=held.value if held and came is not None else source.snapshot,  # pyright: ignore[reportArgumentType] - the store's Json and the canvas source's Json are one shape, typed twice
                as_of=came,
                error=held.error if held else None,
                connector=_connector_name(source.tool)
                if source.kind == "connector" and source.tool
                else None,
            )
        )
    return shown


async def refresh(
    database: sqlite3.Connection,
    canvas_id: str,
    sources: list[Source],
    read: Read,
    now: Callable[[], float],
) -> float | None:
    """Read `canvas_id`'s connector sources, all at once, and keep each answer; skips live reads
    until consent matches the declared connector sources, or when read under `REFRESH_EVERY`
    seconds ago. Answers when it last read them."""
    if consent_state(database, canvas_id, sources) != "allowed":
        return None
    last = canvas_values.refreshed_at(database, canvas_id)
    if last is not None and now() - last < REFRESH_EVERY:
        return last
    return await _read_all(database, canvas_id, sources, read, now)


async def allow_live(
    database: sqlite3.Connection,
    canvas_id: str,
    sources: list[Source],
    read: Read,
    now: Callable[[], float],
) -> float | None:
    """Record consent for `canvas_id`'s current connector sources and immediately refresh them."""
    digest = sources_digest(sources)
    if digest is None:
        return None
    canvas_values.record_consent(database, canvas_id, digest, now())
    database.commit()
    return await _read_all(database, canvas_id, sources, read, now)


async def _read_all(
    database: sqlite3.Connection,
    canvas_id: str,
    sources: list[Source],
    read: Read,
    now: Callable[[], float],
) -> float:
    started = now()
    canvas_values.mark_refreshed(database, canvas_id, started)
    database.commit()
    live = [source for source in sources if source.kind == "connector" and source.tool]
    answers = await asyncio.gather(*(_answer(source, read) for source in live))
    for source, (value, error) in zip(live, answers, strict=True):
        declared = canvas_sources.declaration(source)
        if error is None:
            canvas_values.put(database, canvas_id, source.id, value, now(), declared)
        else:
            canvas_values.failed(database, canvas_id, source.id, error, source.snapshot, declared)
    database.commit()
    return started


async def _answer(source: Source, read: Read) -> tuple[Json, str | None]:
    assert source.tool is not None
    if not canvas_sources.live_read(source.tool):
        return None, f"{source.tool} can't feed a Canvas: it isn't a read through a connection."
    try:
        said = await asyncio.wait_for(read(source.tool, source.arguments or {}), READ_SECONDS)
    except TimeoutError:
        return None, "The read took too long."
    try:
        value: Json = json.loads(said)
    except ValueError:
        value = said
    if isinstance(value, dict) and isinstance(error := value.get("error"), str):
        return None, error
    if canvas_sources.size(value) > canvas_sources.MOST_VALUE_BYTES:
        return None, "The answer is over 64 KB; narrow the source's arguments."
    return value, None
