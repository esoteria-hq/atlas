"""Capture contracts are bounded and require a task-owned graphical display."""

import base64
from pathlib import Path

from fastapi.testclient import TestClient


def test_recording_is_bounded_before_capture_and_headless_capture_fails_clearly(
    service: TestClient,
) -> None:
    owner = {"session_id": "demo", "task_id": "demo-task", "trigger": "chat"}
    too_long = service.post(
        "/computer/record", json={**owner, "recording_id": "demo", "seconds": 121}
    )
    assert too_long.status_code == 422
    screenshot = service.post("/computer/screenshot", json=owner)
    assert screenshot.status_code == 400
    assert "Linux display" in screenshot.json()["error"]


def test_the_page_in_front_prints_to_a_pdf_in_downloads(
    service: TestClient, pages: str, tmp_path: Path
) -> None:
    # Sweep prompt A06 (2026-10-21): "make a PDF of this page" had no tool; browser-use's
    # save_as_pdf prints it with Chrome.
    owner = {"session_id": "pdf", "task_id": "pdf-task", "trigger": "chat"}
    assert (
        service.post(
            "/browser/navigate", json={**owner, "url": f"{pages}/pricing.html"}
        ).status_code
        == 200
    )
    printed = service.post("/computer/page-pdf", json=owner)
    assert printed.status_code == 200, printed.text
    path = printed.json()["path"]
    assert path.startswith("downloads/page-") and path.endswith(".pdf")
    read = service.post("/files/read", json={"task_id": "pdf-task", "path": path})
    assert read.content.startswith(b"%PDF")


def test_a_numbered_picture_boxes_each_element_with_its_number(
    service: TestClient, pages: str
) -> None:
    # browser-use's vision mode draws each element's number on the picture, so a look at a
    # page can name what to click by number instead of by pixel.
    owner = {"session_id": "boxes", "task_id": "boxes-task", "trigger": "chat"}
    service.post("/browser/navigate", json={**owner, "url": f"{pages}/pricing.html"})
    plain = service.post("/browser/picture", json=owner).json()["jpeg"]
    numbered = service.post("/browser/picture", json={**owner, "numbered": True})
    assert numbered.status_code == 200, numbered.text
    assert numbered.json()["jpeg"] != plain
    assert base64.b64decode(numbered.json()["jpeg"])[:3] == b"\xff\xd8\xff"  # still a JPEG
