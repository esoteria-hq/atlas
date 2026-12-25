"""The first scan of the shipped skills in an engine. On a new profile, and after an update that
changes them or the scanner, it takes seconds, and `catalog.catalog` waits for it."""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from atlas import paths
from atlas.skills import catalog

logger = logging.getLogger(__name__)

# One thread of its own, so however many wait in `done`, none holds a thread other work needs.
_THREAD = ThreadPoolExecutor(max_workers=1, thread_name_prefix="skill-scan")
_scanned: set[Path] = set()


async def done() -> None:
    """Returns once the shipped skills are scanned, leaving the event loop free meanwhile. A scan
    that breaks ends the wait too: the caller's own `catalog.catalog` then scans or breaks."""
    root = paths.bundled_skills_dir()
    if root != catalog.SHIPPED_BUNDLED_DIR or root in _scanned:
        return
    try:
        await asyncio.get_running_loop().run_in_executor(_THREAD, catalog.catalog)
        _scanned.add(root)
    except Exception:
        logger.exception("the first scan of the shipped skills broke")
