"""A receiver's refusal of a notice, kept for Admins (`store.notices`) and logged, never with the
notice's content, then answered as the receiver always answered it. One past the hour's most kept
is neither kept nor logged."""

import logging
import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from starlette.responses import JSONResponse

from atlas.store import notices

logger = logging.getLogger(__name__)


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
    if kept:
        logger.warning("%s notice refused on route %s: %s %s", provider, route, reason, detail)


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
