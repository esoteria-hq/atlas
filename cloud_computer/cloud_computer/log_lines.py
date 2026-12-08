"""The cloud computer service's log lines: one UTC-timestamped JSON object each."""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import TextIO

QUIET_HTTP_CLIENTS = ("httpx", "httpx2", "httpcore", "httpcore2")


class _JsonLines(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, object] = {
            "at": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            line["exception"] = self.formatException(record.exc_info)
        elif record.exc_text:
            line["exception"] = record.exc_text
        return json.dumps(line, ensure_ascii=False)


def configure(stream: TextIO | None = None) -> logging.Handler:
    """Send INFO and above to `stream` (stderr by default) as one JSON object per line, keeping
    HTTP clients at WARNING; returns the handler so a caller may remove it."""
    handler = logging.StreamHandler(sys.stderr if stream is None else stream)
    handler.setFormatter(_JsonLines())
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for name in QUIET_HTTP_CLIENTS:
        logging.getLogger(name).setLevel(logging.WARNING)
    return handler
