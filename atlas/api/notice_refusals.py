"""A receiver's refusal of a notice, kept for Admins (`store.notices`) and logged, never with the
notice's content, then answered as the receiver always answered it."""

import logging
import sqlite3
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from starlette.responses import JSONResponse

from atlas.store import notices

logger = logging.getLogger(__name__)

_dropped: Counter[tuple[str, str | None, notices.Bucket]] = Counter()


def refuse(
    database: sqlite3.Connection,
    provider: str,
    route: str,
    reason: str,
    *,
    status: int,
    error: str,
    now: float,
    detail: str = "",
) -> JSONResponse:
    """Keep and log the refusal; returns the answer `{"error": error}` with `status`."""
    note(database, provider, route, reason, status=status, now=now, detail=detail)
    return JSONResponse({"error": error}, status_code=status)


def note(
    database: sqlite3.Connection,
    provider: str,
    route: str,
    reason: str,
    *,
    status: int,
    now: float,
    detail: str = "",
) -> None:
    """Keep and log a refusal answered some other way (Linear's 200 "unused")."""
    try:
        kept = notices.refused(
            database, provider, route, reason, status=status, detail=detail, now=now
        )
    except sqlite3.Error:
        logger.exception("Could not keep a refused %s notice", provider)
        kept = True
    named = in_logs(route)
    bucket = notices.bucket_of(status)
    unknown = bucket is notices.Bucket.UNKNOWN_ROUTE
    capped = (provider, None if unknown else route, bucket)
    if not kept:
        _dropped[capped] += 1
        return
    if dropped := _dropped.pop(capped, 0):
        logger.warning(
            "%d more %s %s notices on %s were dropped, past the %d an hour kept",
            dropped,
            "unused" if bucket is notices.Bucket.UNUSED else "refused",
            provider,
            "unknown routes" if unknown else named,
            notices.MOST_KEPT_AN_HOUR_ON_A_ROUTE,
        )
    logger.warning("%s notice refused on %s: %s %s", provider, named, reason, detail)


def in_logs(route: str) -> str:
    return f"route {route[:4]}…"


class Refuser(Protocol):
    def __call__(self, reason: str, status: int, error: str, detail: str = "") -> JSONResponse: ...


def refuser(
    database: sqlite3.Connection, provider: str, route: str, clock: Callable[[], datetime]
) -> Refuser:
    """`refuse` for one receiver's notice on `route`, said in a reason, a status and an error."""

    def refused(reason: str, status: int, error: str, detail: str = "") -> JSONResponse:
        return refuse(
            database,
            provider,
            route,
            reason,
            status=status,
            error=error,
            now=clock().timestamp(),
            detail=detail,
        )

    return refused
