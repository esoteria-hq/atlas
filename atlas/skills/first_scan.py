"""The first scan of the shipped skills in an engine. On a new profile, and after an update that
changes them or the scanner, it takes seconds, and `catalog.catalog` waits for it."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from atlas import paths
from atlas.skills import catalog

# One thread of its own, so however many wait in `done`, none holds a thread other work needs.
_THREAD = ThreadPoolExecutor(max_workers=1, thread_name_prefix="skill-scan")
_scanned: set[Path] = set()


async def done() -> None:
    """Returns once the shipped skills are scanned, leaving the event loop free meanwhile."""
    root = paths.bundled_skills_dir()
    if root == catalog.SHIPPED_BUNDLED_DIR and root not in _scanned:
        await asyncio.get_running_loop().run_in_executor(_THREAD, catalog.catalog)
        _scanned.add(root)
