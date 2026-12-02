"""A Canvas's live sources at work (.scratch/live-pages/issues/01): each source's value as the
Canvas draws it (the last read or set, else its snapshot), and the read of its connector sources
when it opens in the side pane and on Refresh, as Grok Bot refreshes a Page's sources on open and
on a press. Each read runs one of Atlas's tools that only reads (`canvas_sources.live_read`, checked
again here, not trusted from when the Canvas was written) through the registry with the user's own
connections, outside any run, and at most every `REFRESH_EVERY` seconds per Canvas
(docs/adr/2026-11-02-live-canvas-sources-only-read.md)."""

import asyncio
import json
import sqlite3
from collections.abc import Awaitable, Callable

from atlas.api.contracts.canvases import CanvasSourceView
from atlas.store import canvas_values
from atlas.tools import canvas_sources
from atlas.tools.canvas_sources import Json, Source

# The least time between two reads of one Canvas's connectors.
REFRESH_EVERY = 2.0
# The longest one source's read may take.
READ_SECONDS = 30.0

# Runs one connector read: the tool, its arguments; its answer as the tool gave it.
type Read = Callable[[str, dict[str, Json]], Awaitable[str]]


def views(
    database: sqlite3.Connection, canvas_id: str, sources: list[Source]
) -> list[CanvasSourceView]:
    """Each declared source's value as the Canvas draws it, in the block's order."""
    kept = canvas_values.kept(database, canvas_id)
    shown: list[CanvasSourceView] = []
    for source in sources:
        held = kept.get(source.id)
        if held is not None and held.declared != canvas_sources.declaration(source):
            # Kept for how an earlier version declared it.
            held = None
        came = held.as_of if held and held.as_of > 0 else None
        shown.append(
            CanvasSourceView(
                id=source.id,
                kind=source.kind,
                value=held.value if held and came is not None else source.snapshot,  # pyright: ignore[reportArgumentType] - the store's Json and the canvas source's Json are one shape, typed twice
                as_of=came,
                error=held.error if held else None,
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
    """Read `canvas_id`'s connector sources, all at once, and keep each answer; nothing when it
    read them under `REFRESH_EVERY` seconds ago. Answers when it last read them."""
    last = canvas_values.refreshed_at(database, canvas_id)
    if last is not None and now() - last < REFRESH_EVERY:
        return last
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
    """One source's newest value, or why there is none."""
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
