"""Scrub credential-bearing messages and exception traces before log handlers receive records."""

import logging
import traceback
from collections.abc import Callable
from typing import Any

from atlas.text_security import redact_log

_installed_factory: Callable[..., logging.LogRecord] | None = None


def install() -> None:
    """Install once, preserving any earlier record factory; never retain raw exception tuples."""
    global _installed_factory
    previous = logging.getLogRecordFactory()
    if previous is _installed_factory:
        return

    def record(*args: Any, **kwargs: Any) -> logging.LogRecord:
        item = previous(*args, **kwargs)
        try:
            item.msg = redact_log(item.getMessage())
        except (TypeError, ValueError, KeyError, IndexError):
            item.msg = "Log message suppressed because formatting failed."
        item.args = ()
        if item.exc_info:
            item.exc_text = redact_log("".join(traceback.format_exception(*item.exc_info)))
            item.exc_info = None
        elif item.exc_text:
            item.exc_text = redact_log(item.exc_text)
        if item.stack_info:
            item.stack_info = redact_log(item.stack_info)
        return item

    _installed_factory = record
    logging.setLogRecordFactory(record)
