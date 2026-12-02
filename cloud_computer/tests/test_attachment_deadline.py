"""Upload staging shares the action deadline and never attaches files after it expires."""

import time
from pathlib import Path

import pytest

from tests.conftest import service_on
from tests.test_working_a_page import ref_of


def test_slow_staging_expires_without_attaching_and_later_upload_still_works(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = {"session_id": "upload-deadline", "task_id": "upload-deadline", "trigger": "chat"}
    write_bytes = Path.write_bytes
    delayed = False

    def slow_write(path: Path, content: bytes) -> int:
        nonlocal delayed
        if "upload-staging" in path.parts:
            delayed = True
            time.sleep(4)
        return write_bytes(path, content)

    with service_on(data_dir, give_up_after=3) as service:
        written = service.post(
            "/files/write", json={**owner, "path": "work/report.txt", "content": "Original report"}
        )
        assert written.status_code == 200, written.text
        opened = service.post(
            "/browser/navigate", json={**owner, "url": pages + "/attachments.html"}
        )
        assert opened.status_code == 200, opened.text
        with monkeypatch.context() as fault:
            fault.setattr(Path, "write_bytes", slow_write)
            expired = service.post(
                "/browser/upload",
                json={
                    **owner,
                    "ref": ref_of(opened.json(), "file", "Attachments"),
                    "path": "work/report.txt",
                },
            )
        assert delayed, "The upload must reach the delayed external file write."
        assert expired.status_code == 504, expired.text
        current = service.post("/browser/snapshot", json=owner)
        assert current.status_code == 200, current.text
        assert "No files selected" in current.json()["snapshot"]
        selected = service.post(
            "/browser/upload",
            json={
                **owner,
                "ref": ref_of(current.json(), "file", "Attachments"),
                "path": "work/report.txt",
            },
        )
        assert selected.status_code == 200, selected.text
        assert selected.json()["control"]["matches"] is True
        assert "Original report" in selected.json()["snapshot"]
