"""Long transfers retain one task identity beyond the initiating action deadline."""

import hashlib
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.conftest import ASKER, apply_page_change
from tests.test_working_a_page import ref_of


def test_a_slow_transfer_can_be_observed_without_repeating_the_export(
    service: TestClient, pages: str, page_signal: str
) -> None:
    owner = {**ASKER, "task_id": "slow-export", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    opened = service.post(
        "/browser/navigate", json={**owner, "url": f"{pages}/slow-export.html?signal={page_signal}"}
    )
    assert opened.status_code == 200, opened.text
    initiated = service.post(
        "/browser/click", json={**owner, "ref": ref_of(opened.json(), "link", "Export once")}
    )
    assert initiated.status_code == 200, initiated.text
    status = service.post("/downloads/status", json=owner)
    assert status.status_code == 200, status.text
    [progress] = status.json()["downloads"]
    assert progress["state"] == "progressing"
    assert progress["file"] is None
    identity = progress["id"]
    deadline = time.monotonic() + 10
    while progress["state"] == "progressing":
        assert time.monotonic() < deadline
        time.sleep(0.1)
        status = service.post("/downloads/status", json=owner)
        assert status.status_code == 200, status.text
        [progress] = status.json()["downloads"]
        assert progress["id"] == identity
    assert progress["state"] == "completed", progress
    file = service.post(
        "/files/read", json={"task_id": "slow-export", "epoch": 1, "path": progress["file"]["path"]}
    )
    assert file.content == b"name\nPriya\nDana\nRosa\nLee"
    assert httpx.get(f"{pages}/page-signals/{page_signal}").text == "1"
    assert service.post("/tasks/stop", json=owner).status_code == 200
    retained = service.post("/downloads/status", json=owner)
    assert retained.status_code == 200, retained.text
    assert retained.json()["downloads"][0]["id"] == identity


def test_downloads_during_private_takeover_are_not_observed_or_kept(
    service: TestClient, data_dir: Path, pages: str, page_signal: str
) -> None:
    owner = {**ASKER, "task_id": "private-download", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    opened = service.post(
        "/browser/navigate",
        json={**owner, "url": f"{pages}/download-feedback.html?change={page_signal}"},
    )
    assert opened.status_code == 200, opened.text
    assert service.post("/screen/take-over", json={"task_id": owner["task_id"]}).status_code == 200
    try:
        apply_page_change(pages, page_signal)
        deadline = time.monotonic() + 5
        while httpx.get(f"{pages}/page-signals/{page_signal}seen").text != "visited":
            assert time.monotonic() < deadline
            time.sleep(0.05)
        time.sleep(0.25)
        status = service.post("/downloads/status", json=owner)
        assert status.status_code == 200, status.text
        assert status.json()["downloads"] == [], status.text
        # The user's private file must not stay where the task's commands can read it.
        task = data_dir / "tasks" / hashlib.sha256(b"private-download").hexdigest()
        time.sleep(1)
        deadline = time.monotonic() + 5
        while kept := list((task / "downloads").iterdir()):
            assert time.monotonic() < deadline, kept
            time.sleep(0.1)
    finally:
        assert (
            service.post("/screen/hand-back", json={"task_id": owner["task_id"]}).status_code == 200
        )


def test_a_failed_transfer_never_exposes_partial_bytes_as_a_completed_file(
    service: TestClient, pages: str, page_signal: str
) -> None:
    opened = service.post(
        "/browser/navigate",
        json={**ASKER, "url": f"{pages}/slow-export.html?fail&signal={page_signal}"},
    )
    assert opened.status_code == 200, opened.text
    initiated = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened.json(), "link", "Export once")}
    )
    assert initiated.status_code in (200, 504), initiated.text
    status = service.post("/downloads/status", json=ASKER)
    assert status.status_code == 200, status.text
    [row] = status.json()["downloads"]
    assert row["state"] == "failed", row
    assert row["file"] is None


def test_retained_downloads_survive_service_restart_without_allocating_a_browser(
    pages: str, tmp_path: Path
) -> None:
    from tests.conftest import service_on

    with service_on(tmp_path) as before:
        page = before.post(
            "/browser/navigate", json={**ASKER, "url": f"{pages}/download-feedback.html"}
        )
        assert page.status_code == 200, page.text
        result = before.post(
            "/browser/click", json={**ASKER, "ref": ref_of(page.json(), "link", "Export leads")}
        )
        assert result.status_code == 200, result.text
        [original] = before.post("/downloads/status", json=ASKER).json()["downloads"]
    with service_on(tmp_path) as after:
        status = after.post("/downloads/status", json=ASKER)
        assert status.status_code == 200, status.text
        [retained] = status.json()["downloads"]
        assert retained["id"] == original["id"]
        assert retained["state"] == "completed"
        assert (
            after.post("/files/read", json={"path": retained["file"]["path"]}).content
            == b"name\nPriya\n"
        )


def test_observer_disconnect_persists_uncertainty_without_another_browser_action(
    service: TestClient, pages: str, page_signal: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    import threading
    from typing import Any

    from cdp_use import CDPClient

    disconnect, closed = threading.Event(), threading.Event()
    send = CDPClient.send_raw

    async def intercepted(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        result = await send(client, method, params, session_id)
        if method == "Browser.setDownloadBehavior" and params.get("behavior") == "allowAndName":

            async def drop_observer() -> None:
                assert await asyncio.to_thread(disconnect.wait, 5)
                assert client.ws is not None
                await client.ws.close()
                closed.set()

            asyncio.create_task(drop_observer())
        return result

    monkeypatch.setattr(CDPClient, "send_raw", intercepted)
    page = service.post(
        "/browser/navigate", json={**ASKER, "url": f"{pages}/slow-export.html?signal={page_signal}"}
    )
    assert page.status_code == 200, page.text
    result = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page.json(), "link", "Export once")}
    )
    assert result.status_code == 200, result.text
    disconnect.set()
    assert closed.wait(5)
    deadline = time.monotonic() + 1
    while True:
        status = service.post("/downloads/status", json=ASKER)
        assert status.status_code == 200, status.text
        [row] = status.json()["downloads"]
        if row["state"] != "progressing":
            break
        assert time.monotonic() < deadline, status.text
        time.sleep(0.05)
    assert row["state"] == "unknown", row
    assert row["file"] is None
    assert httpx.get(f"{pages}/page-signals/{page_signal}").text == "1"
