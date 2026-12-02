"""A task's page-address note never stops its browser from starting after a badly timed stop."""

import hashlib
import json
import threading
from pathlib import Path

import pytest

from cloud_computer.browser_checkpoint import checkpoint
from tests.conftest import service_on

OWNER = {"session_id": "noted-page", "trigger": "chat", "task_id": "noted-page"}


def _note(data_dir: Path) -> Path:
    task = hashlib.sha256(OWNER["task_id"].encode()).hexdigest()
    return data_dir / "tasks" / task / "browser-profile" / "atlas-page.json"


@pytest.mark.parametrize(
    "broken", [b"", b'{"url": "http://127.0.0.1:1/pri', b"\xff\xfe\x00garbage"]
)
def test_a_broken_note_starts_the_tasks_browser_on_a_blank_page(
    tmp_path: Path, pages: str, broken: bytes
) -> None:
    with service_on(tmp_path) as before:
        opened = before.post("/browser/navigate", json={**OWNER, "url": f"{pages}/pricing.html"})
        assert opened.status_code == 200
    note = _note(tmp_path)
    assert note.is_file()
    note.write_bytes(broken)
    with service_on(tmp_path) as after:
        page = after.post("/browser/snapshot", json=OWNER)
        assert page.status_code == 200
        assert not page.json()["url"].startswith("http")


def test_a_reader_only_ever_sees_a_whole_note(tmp_path: Path) -> None:
    """Whatever instant the machine stops at, a wake reads the old note or the new one."""
    note = tmp_path / "atlas-page.json"
    addresses = [f"https://example.com/{'a' * 4000}", "https://example.com/short"]
    checkpoint(note, addresses[0])
    stop = threading.Event()

    def keep_writing() -> None:
        index = 0
        while not stop.is_set():
            index += 1
            checkpoint(note, addresses[index % 2])

    writer = threading.Thread(target=keep_writing)
    writer.start()
    seen: list[str] = []
    try:
        for _ in range(3000):
            seen.append(json.loads(note.read_bytes())["url"])
    finally:
        stop.set()
        writer.join()
    assert set(seen) <= set(addresses)
    assert [path.name for path in tmp_path.iterdir()] == ["atlas-page.json"]
