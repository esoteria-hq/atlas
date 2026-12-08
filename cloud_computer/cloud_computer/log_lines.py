"""The cloud computer service's log lines: one UTC-timestamped JSON object each."""

import json
import logging
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from typing import TextIO

INFO_LOGGERS = ("cloud_computer", "uvicorn.error")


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


def configure(stream: TextIO | None = None) -> Callable[[], None]:
    """Send WARNING and above from root and INFO and above from `INFO_LOGGERS` to `stream`
    (stderr by default) as one JSON object per line; returns a callback that removes the handler
    and restores every touched logger's level."""
    handler = logging.StreamHandler(sys.stderr if stream is None else stream)
    handler.setFormatter(_JsonLines())
    root = logging.getLogger()
    opted_in = tuple(logging.getLogger(name) for name in INFO_LOGGERS)
    previous_levels = [(root, root.level), *((logger, logger.level) for logger in opted_in)]
    root.addHandler(handler)
    root.setLevel(logging.WARNING)
    for logger in opted_in:
        logger.setLevel(logging.INFO)

    def restore() -> None:
        root.removeHandler(handler)
        for logger, level in previous_levels:
            logger.setLevel(level)

    return restore
