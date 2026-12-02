"""The PDF of pages a published file's preview draws when Atlas made it: its rendered preview, the
PDF copy LibreOffice made when it was published, else, for a Word, PowerPoint or Excel file with
neither, the pages the document worker draws of it the first time a preview asks, kept as its
rendered preview."""

import asyncio
import base64
import logging
import sqlite3
import time
from contextlib import closing
from pathlib import PurePosixPath

from atlas.document_models import DocumentSpec
from atlas.integrations import document_runtime
from atlas.one_off_tasks import OneOffTasks
from atlas.store import db, document_checks, published_files

# The Office files the document worker draws pages of (`document_worker.check`, the old formats by
# converting them first); it refuses OpenDocument files.
_DRAWN = {".docx", ".pptx", ".xlsx", ".doc", ".ppt", ".xls"}
# Under the desktop's 30-second request timeout: a longer drawing goes on, for the next read.
WAIT_SECONDS = 25.0
# After a drawing that failed (the worker stopped, its pages couldn't be kept), so reads don't keep
# the one document worker busy; a file the worker drew no pages of isn't drawn again.
RETRY_AFTER_SECONDS = 60.0
# One drawing per file at a time, on the event loop that started it.
_drawing: dict[str, asyncio.Task[None]] = {}
_undrawable: set[str] = set()
_failed_at: dict[str, float] = {}


class StillDrawing(ValueError):
    """The pages are still being drawn after the read's wait; a later read finds them."""


def kept(database: sqlite3.Connection, file_id: str) -> tuple[bytes, str]:
    """The PDF already kept for `file_id` and its digest: its rendered preview, else its PDF copy.
    Raises ValueError when it has neither."""
    try:
        return document_checks.preview(database, file_id)
    except ValueError:
        file = published_files.find(database, file_id)
        if file is None or file.pdf_copy_id is None:
            raise
        copy = published_files.find(database, file.pdf_copy_id)
        assert copy is not None
        return published_files.whole(database, copy), copy.digest


async def pages(
    database: sqlite3.Connection,
    file_id: str,
    one_offs: OneOffTasks,
    *,
    wait: float | None = None,
) -> tuple[bytes, str]:
    """`kept`, else the pages drawn now of a file the worker can draw, beside the checks it already
    has, if any, the drawing a one-off task of `one_offs`. Waits for them up to `wait` seconds
    (`WAIT_SECONDS`), then raises StillDrawing; raises ValueError when there are none."""
    try:
        return kept(database, file_id)
    except ValueError:
        file = published_files.find(database, file_id)
        if file is None or not _may_draw(file):
            raise
    await _drawn(file, one_offs, WAIT_SECONDS if wait is None else wait)
    return kept(database, file_id)


def _may_draw(file: published_files.PublishedFile) -> bool:
    failed = _failed_at.get(file.id)
    return (
        file.kind == "office"
        and PurePosixPath(file.name).suffix.lower() in _DRAWN
        and file.id not in _undrawable
        # real clock: a retry's backoff after a drawing failed
        and (failed is None or time.monotonic() - failed >= RETRY_AFTER_SECONDS)
    )


async def _drawn(file: published_files.PublishedFile, one_offs: OneOffTasks, wait: float) -> None:
    loop = asyncio.get_running_loop()
    drawing = _drawing.get(file.id)
    if drawing is None or drawing.get_loop() is not loop:
        drawing = one_offs.spawn("page_drawing", _draw(file))
        _drawing[file.id] = drawing
        drawing.add_done_callback(
            lambda done: _drawing.pop(file.id) if _drawing.get(file.id) is done else None
        )
    try:
        # Shielded: a read that gives up or goes away leaves the drawing to finish for the next.
        await asyncio.wait_for(asyncio.shield(drawing), max(wait, 0))
    except TimeoutError as error:
        raise StillDrawing("Atlas is still drawing these pages.") from error


async def _draw(file: published_files.PublishedFile) -> None:
    try:
        content = await asyncio.to_thread(_read, file)
        result = await document_runtime.generate(
            DocumentSpec(name=file.name, mode="inspect"), content
        )
        if not result.preview:
            _undrawable.add(file.id)
            return
        await asyncio.to_thread(_keep, file.id, base64.b64decode(result.preview))
    except (ValueError, OSError, sqlite3.Error) as error:
        # real clock: a retry's backoff after a drawing failed
        _failed_at[file.id] = time.monotonic()
        logging.getLogger(__name__).warning("%s: its pages weren't drawn: %s", file.name, error)


# Off the event loop, each on a connection of its own: the read that started the drawing may have
# closed its socket's, and a connection is used by one thread at a time.
def _read(file: published_files.PublishedFile) -> bytes:
    with closing(db.open_database()) as database:
        return published_files.whole(database, file)


def _keep(file_id: str, preview: bytes) -> None:
    with closing(db.open_database()) as database:
        try:
            kept(database, file_id)
        except ValueError:
            # Drawing the pages checks nothing Atlas was asked for: a file keeps the checks it has.
            document_checks.save(
                database, file_id, document_checks.read(database, file_id), preview
            )
