"""Value-free phase durations for diagnosing cloud work without logging pages or credentials."""

import hashlib
import json
import logging
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Literal

logger = logging.getLogger(__name__)
type Phase = Literal["admission", "readiness", "dispatch", "browser_tool", "artifact"]


@contextmanager
def phase(
    name: Phase,
    session_id: str | None,
    clock: Callable[[], float] = time.monotonic,  # real clock: measures a phase
) -> Generator[None]:
    """Measure one phase, including failure; nested phases overlap and must not be added."""
    started = clock()
    returned = False
    try:
        yield
        returned = True
    finally:
        logger.info(
            "cloud_computer_phase %s",
            json.dumps(
                {
                    "phase": name,
                    "session": hashlib.sha256(session_id.encode()).hexdigest()[:16]
                    if session_id
                    else None,
                    "elapsed_seconds": round(max(0, clock() - started), 6),
                    "outcome": "returned" if returned else "raised",
                }
            ),
        )
