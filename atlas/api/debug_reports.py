"""POST /client/debug-report: Help, Save a debug report…. The desktop posts its log, gzipped, and
names the open chat when the user includes it; the engine answers with the report as one zip
(`atlas.debug_report`) and keeps nothing of it. It changes nothing, so it takes no request key.
The chat's Trace is read and masked off the event loop, a run at a time, so the app's other
requests go on while a long chat's report is made."""

import asyncio
import logging
import sqlite3
import zlib
from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response

from atlas import config, debug_report
from atlas.store import db, sessions

logger = logging.getLogger(__name__)

# The desktop keeps at most four 5 MB log files (desktop/src/main/log-file.ts), a tenth of that
# gzipped.
MAX_LOGS_BYTES = 10 * 1024 * 1024
_GZIP = b"\x1f\x8b"


def add_debug_report_routes(
    app: FastAPI, database: sqlite3.Connection, clock: Callable[[], datetime]
) -> None:
    @app.post("/client/debug-report")
    async def make_debug_report(request: Request, session: str | None = None) -> Response:
        body = await _logs(request)
        places = debug_report.Places.here()
        chat = None
        if session is not None:
            found = sessions.find_session(database, session)
            if found is None:
                raise HTTPException(404, "That chat is no longer in Atlas.")
            chat = await asyncio.to_thread(_chat_trace, found, places.key_file)
        desktop_log = None
        if body:
            try:
                desktop_log = await asyncio.to_thread(debug_report.tail_of_gzip, body)
            except zlib.error as error:
                raise HTTPException(400, "The desktop's log is sent gzipped.") from error
        report = await asyncio.to_thread(
            debug_report.built,
            made=clock(),
            chat=chat,
            desktop_log=desktop_log,
            places=places,
        )
        logger.info(
            "made a debug report for profile %s: %d bytes, %s",
            config.profile_name(),
            len(report),
            f"with session {session}" if session else "without a chat",
        )
        return Response(report, media_type="application/zip")


# On a connection of its own that only reads: a connection is used by one thread at a time.
def _chat_trace(session: sessions.Session, key_file: Path) -> debug_report.Chat:
    with closing(db.open_database()) as database:
        database.execute("PRAGMA query_only=ON")
        return debug_report.chat_trace(database, session, key_file)


async def _logs(request: Request) -> bytes:
    """The request's body, refused past `MAX_LOGS_BYTES` (413) or when it isn't gzip (400)."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_LOGS_BYTES:
            raise HTTPException(413, "The desktop's log is at most 10 MiB, gzipped.")
    if body and not body.startswith(_GZIP):
        raise HTTPException(400, "The desktop's log is sent gzipped.")
    return bytes(body)
