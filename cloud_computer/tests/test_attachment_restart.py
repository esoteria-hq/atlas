"""A cold service/browser restart removes abandoned immutable upload copies before new uploads."""

import asyncio
import hashlib
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from cloud_computer.browser import Browser
from tests.conftest import service_on
from tests.test_browser_process_recovery import kill_task_chrome
from tests.test_working_a_page import ref_of

_CRASH_AFTER_UPLOAD = """
import os, sys
from pathlib import Path
from tests.conftest import service_on
from tests.test_working_a_page import ref_of

owner = {"session_id": "upload-crash", "task_id": "upload-crash", "trigger": "chat"}
service = service_on(Path(sys.argv[1]), give_up_after=25)
service.__enter__()
written = service.post("/files/write", json={
    **owner, "path": "work/selected.txt", "content": "Before crash"
})
assert written.status_code == 200, written.text
page = service.post("/browser/navigate", json={**owner, "url": sys.argv[2] + "/attachments.html"})
assert page.status_code == 200, page.text
selected = service.post("/browser/upload", json={
    **owner, "ref": ref_of(page.json(), "file", "Attachments"), "path": "work/selected.txt"
})
assert selected.status_code == 200, selected.text
assert selected.json()["control"]["matches"] is True
os._exit(0)
"""


def test_cancelled_start_finishes_abandoned_file_cleanup_before_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    staging = tmp_path / "upload-staging"
    staging.mkdir()
    (staging / "old.txt").write_text("Abandoned selection")
    reached, finish = threading.Event(), threading.Event()
    remove = shutil.rmtree

    def held_remove(path: object, *args: object, **kwargs: object) -> None:
        if path == staging:
            reached.set()
            assert finish.wait(10), "The test must release filesystem cleanup."
        remove(path, *args, **kwargs)  # pyright: ignore[reportCallIssue, reportArgumentType] - the stand-in passes rmtree's own arguments through

    monkeypatch.setattr(shutil, "rmtree", held_remove)

    async def exercise() -> None:
        browser = Browser(tmp_path, headless=True)
        starting = asyncio.create_task(browser.start())
        try:
            assert await asyncio.to_thread(reached.wait, 10), "Startup never reached cleanup."
            starting.cancel()
            await asyncio.sleep(0)
            starting.cancel()
            await asyncio.sleep(0)
            assert not starting.done(), (
                "Startup left filesystem deletion running after cancellation."
            )
        finally:
            finish.set()
            with pytest.raises(asyncio.CancelledError):
                await starting
            await browser.close()
        assert not staging.exists()
        replacement = Browser(tmp_path, headless=True)
        try:
            await replacement.start()
            (staging).mkdir()
            selected = staging / "new.txt"
            selected.write_text("New selection")
            assert selected.read_text() == "New selection"
        finally:
            await replacement.close()

    asyncio.run(exercise())


def test_cold_restart_reclaims_abandoned_uploads_and_preserves_original_files(
    data_dir: Path, pages: str
) -> None:
    task = "upload-crash"
    owner = {"session_id": task, "task_id": task, "trigger": "chat"}
    root = data_dir / "tasks" / hashlib.sha256(task.encode()).hexdigest()
    subprocess.run(
        [sys.executable, "-c", _CRASH_AFTER_UPLOAD, str(data_dir), pages],
        check=True,
        timeout=60,
        stdout=subprocess.DEVNULL,
    )
    staged = [path for path in (root / "upload-staging").rglob("*") if path.is_file()]
    assert staged, "The crashed service must leave actual selected copies behind."
    kill_task_chrome(data_dir, task)

    with service_on(data_dir, give_up_after=25) as service:
        page = service.post("/browser/navigate", json={**owner, "url": pages + "/attachments.html"})
        assert page.status_code == 200, page.text
        assert not any(path.exists() for path in staged), (
            "Cold restart retained abandoned upload copies."
        )
        assert (root / "work" / "selected.txt").read_text() == "Before crash"
        selected = service.post(
            "/browser/upload",
            json={
                **owner,
                "ref": ref_of(page.json(), "file", "Attachments"),
                "path": "work/selected.txt",
            },
        )
        assert selected.status_code == 200, selected.text
        read_back = service.post(
            "/browser/click",
            json={**owner, "ref": ref_of(selected.json(), "button", "Read selected files later")},
        )
        assert read_back.status_code == 200, read_back.text
        assert "Before crash" in read_back.json()["snapshot"]
        assert "NotFoundError" not in read_back.json()["snapshot"]
