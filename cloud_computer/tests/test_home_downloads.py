"""Every task's browser downloads land in the home folder's one downloads folder under the site's
own file name, through the guarded HTTP boundary, while each download is still attributed to the
task whose browser made it."""

from pathlib import Path

from fastapi.testclient import TestClient

from cloud_computer.workspaces import Workspaces
from tests.conftest import ASKER, service_on
from tests.test_working_a_page import ref_of

MONDAY: dict[str, object] = {
    **ASKER,
    "task_id": "monday-task",
    "epoch": 1,
    "folder": "chats/Lead list",
}
TUESDAY: dict[str, object] = {
    **ASKER,
    "task_id": "tuesday-task",
    "epoch": 1,
    "folder": "chats/Refresh",
}


def _reading(task: dict[str, object], path: object) -> dict[str, object]:
    return {**{key: task[key] for key in ("task_id", "epoch", "folder")}, "path": path}


def _export(service: TestClient, pages: str, task: dict[str, object]) -> dict[str, object]:
    claim = {key: value for key, value in task.items() if key != "folder"}
    assert service.post("/tasks/claim", json=claim).status_code == 200
    page = service.post(
        "/browser/navigate", json={**task, "url": f"{pages}/download-feedback.html"}
    )
    assert page.status_code == 200, page.text
    clicked = service.post(
        "/browser/click", json={**task, "ref": ref_of(page.json(), "link", "Export leads")}
    )
    assert clicked.status_code == 200, clicked.text
    [download] = clicked.json()["download_updates"]
    return download


def test_two_tasks_downloading_one_name_keep_both_in_the_one_downloads_folder(
    service: TestClient, pages: str
) -> None:
    first = _export(service, pages, MONDAY)
    second = _export(service, pages, TUESDAY)

    assert first["path"] == "~/downloads/leads.csv"
    assert second["path"] == "~/downloads/leads (1).csv"
    for path in (first["path"], second["path"]):
        read = service.post("/files/read", json=_reading(MONDAY, path))
        assert read.content == b"name\nPriya\n"
    legacy = service.post("/files/read", json=_reading(TUESDAY, "downloads/leads.csv"))
    assert legacy.content == b"name\nPriya\n"


def test_a_download_in_the_shared_folder_is_still_attributed_to_its_own_task(
    service: TestClient, pages: str
) -> None:
    _export(service, pages, MONDAY)
    _export(service, pages, TUESDAY)

    def files(task: dict[str, object]) -> list[str]:
        status = service.post("/downloads/status", json=task)
        assert status.status_code == 200, status.text
        return [row["file"]["path"] for row in status.json()["downloads"] if row["file"]]

    assert files(MONDAY) == ["~/downloads/leads.csv"]
    assert files(TUESDAY) == ["~/downloads/leads (1).csv"]


def test_a_task_naming_no_folder_still_downloads_into_its_own_folder(
    service: TestClient, pages: str
) -> None:
    old = {k: v for k, v in MONDAY.items() if k != "folder"}
    download = _export(service, pages, old)

    assert download["path"] == "downloads/leads.csv"
    read = service.post(
        "/files/read", json={"task_id": "monday-task", "epoch": 1, "path": download["path"]}
    )
    assert read.content == b"name\nPriya\n"


def test_a_task_that_named_its_folder_before_a_restart_still_downloads_into_the_home_folder(
    data_dir: Path, pages: str
) -> None:
    """A screen ticket or the dock names no folder; the task's folder is remembered across a
    restart of the service."""
    with service_on(data_dir) as service:
        claim = {key: value for key, value in MONDAY.items() if key != "folder"}
        assert service.post("/tasks/claim", json=claim).status_code == 200
        written = service.post(
            "/files/write", json={**MONDAY, "path": "leads.csv", "content": "Acme"}
        )
        assert written.status_code == 200
    assert Workspaces(data_dir).last_task_folder("monday-task") == "chats/Lead list"

    old = {k: v for k, v in MONDAY.items() if k != "folder"}
    with service_on(data_dir) as service:
        download = _export(service, pages, old)

    assert download["path"] == "~/downloads/leads.csv"
