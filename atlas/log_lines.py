"""The engine's log lines: one JSON object each, stamped with the profile and, inside a run, its run
and session, inside a job its job and job run (Hermes's `hermes_logging.py` stamps its session the
same way)."""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import TextIO

from atlas.bearer import RefusedSocketsAreNoError
from atlas.store import runs

# The HTTP clients' loggers write a line per request at INFO; at WARNING they keep what failed.
QUIET_HTTP_CLIENTS = ("httpx", "httpx2", "httpcore", "httpcore2")


class _JsonLines(logging.Formatter):
    def __init__(self, profile: str) -> None:
        super().__init__()
        self._profile = profile

    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, object] = {
            "at": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "profile": self._profile,
        }
        running, in_job = runs.current.get(), runs.job.get()
        if running is not None:
            line["run"], line["session"] = running.id, running.session_id
        if in_job is not None:
            line["job"], line["job_run"] = in_job.job_id, in_job.job_run_id
        if record.exc_info:
            line["exception"] = self.formatException(record.exc_info)
        elif record.exc_text:
            # The trace as `credential_logging` left it, already scrubbed.
            line["exception"] = record.exc_text
        return json.dumps(line, ensure_ascii=False)


def configure(stream: TextIO = sys.stderr, *, profile: str) -> logging.Handler:
    """Send every INFO line and above to `stream` (stderr: the journal on the server) as JSON,
    stamped `profile` (the gateway's and the machine broker's say which they are), but only
    WARNING and above from the HTTP clients (`QUIET_HTTP_CLIENTS`), and no unfinished-handshake
    ERROR for a socket refused as expected (`bearer.RefusedSocketsAreNoError`); returns the
    handler, which a caller may remove."""
    handler = logging.StreamHandler(stream)
    handler.setFormatter(_JsonLines(profile))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for name in QUIET_HTTP_CLIENTS:
        logging.getLogger(name).setLevel(logging.WARNING)
    uvicorn_errors = logging.getLogger("uvicorn.error")
    if not any(isinstance(f, RefusedSocketsAreNoError) for f in uvicorn_errors.filters):
        uvicorn_errors.addFilter(RefusedSocketsAreNoError())
    return handler
