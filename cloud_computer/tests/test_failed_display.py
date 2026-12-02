"""A failed task browser allocation cannot hold the queue ahead of unrelated tasks."""

import asyncio
from pathlib import Path

import pytest

from cloud_computer.browsers import Browsers


def test_failed_startup_releases_the_display_queue(tmp_path: Path) -> None:
    async def exercise() -> None:
        browsers = Browsers(
            tmp_path,
            headless=True,
            chrome=None,
            give_up_after=3,
            wait_for_turn=1,
            holder_quiet_after=30,
            parked_for=60,
        )
        root = browsers.root("broken")
        root.parent.mkdir(parents=True)
        root.write_text("A file obstructs this task's retained folder.")
        try:
            with pytest.raises(OSError):
                async with browsers.select("broken"):
                    pytest.fail("An obstructed browser folder cannot open")
            async with browsers.select("working") as entry:
                assert entry.task_id == "working"
        finally:
            await browsers.close()

    asyncio.run(exercise())
