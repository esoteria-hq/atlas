"""Request cancellation does not erase finalization of already completed browser bytes."""

import asyncio
import os
import threading
from pathlib import Path
from typing import Any

import pytest

from cloud_computer.browser import Browser
from tests.test_working_a_page import ref_of


def test_canceling_a_read_keeps_the_completed_download_receipt(
    tmp_path: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def exercise() -> None:
        reached, release = threading.Event(), threading.Event()
        link = os.link

        def gated(source: Any, destination: Any, **options: Any) -> None:
            if destination == "leads.csv":
                reached.set()
                assert release.wait(10)
            link(source, destination, **options)

        monkeypatch.setattr(os, "link", gated)
        browser = Browser(tmp_path, headless=True)
        clicking: asyncio.Task[Any] | None = None
        try:
            await browser.start()
            page = await browser.navigate(f"{pages}/download-feedback.html")
            clicking = asyncio.create_task(
                browser.click(ref_of(page.model_dump(), "link", "Export leads"))
            )
            assert await asyncio.to_thread(reached.wait, 5)
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(browser.snapshot(), timeout=0.5)
            release.set()
            await clicking
            observed = await browser.snapshot()
            [row] = observed.download_status
            assert row.state == "completed"
            assert row.file is not None
            assert (tmp_path / row.file.path).read_bytes() == b"name\nPriya\n"
        finally:
            release.set()
            if clicking is not None:
                await asyncio.gather(clicking, return_exceptions=True)
            await browser.close()

    asyncio.run(exercise())
