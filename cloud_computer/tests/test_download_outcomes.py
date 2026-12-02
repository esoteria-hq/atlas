"""Browser exports identify the completed task file through the guarded HTTP boundary."""

from fastapi.testclient import TestClient

from tests.conftest import ASKER
from tests.test_working_a_page import open_page, ref_of


def test_click_reports_the_actual_completed_download(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/download-feedback.html")
    response = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "link", "Export leads")}
    )
    assert response.status_code == 200, response.text
    [download] = response.json()["download_updates"]
    assert download["path"] == "downloads/leads.csv"
    assert download["name"] == "leads.csv"
    assert download["size"] == 11
    content = service.post("/files/read", json={"path": download["path"]})
    assert content.status_code == 200
    assert content.content == b"name\nPriya\n"


def test_repeated_suggested_names_identify_distinct_files(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/download-feedback.html")
    first = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "link", "Export leads")}
    )
    assert first.status_code == 200, first.text
    second = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(first.json(), "link", "Export leads")}
    )
    assert second.status_code == 200, second.text
    a, b = first.json()["download_updates"][0], second.json()["download_updates"][0]
    assert a["path"] != b["path"]
    assert service.post("/files/read", json={"path": b["path"]}).content == b"name\nPriya\n"


def test_pixel_click_returns_the_download_from_its_own_task(
    service: TestClient, pages: str
) -> None:
    owner = {**ASKER, "task_id": "export-task", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    opened = service.post(
        "/browser/navigate", json={**owner, "url": f"{pages}/download-feedback.html"}
    )
    assert opened.status_code == 200, opened.text
    picture = service.post("/browser/observe", json=owner)
    assert picture.status_code == 200, picture.text
    target = {**owner, "observation_id": picture.json()["observation_id"], "x": 40, "y": 40}
    evidence = service.post("/browser/pixel-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    clicked = service.post(
        "/browser/click-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert clicked.status_code == 200, clicked.text
    [download] = clicked.json()["download_updates"]
    assert download["path"] == "downloads/leads.csv"
    assert (
        service.post(
            "/files/read", json={"task_id": owner["task_id"], "epoch": 1, "path": download["path"]}
        ).content
        == b"name\nPriya\n"
    )


def test_a_late_download_is_observed_without_claiming_the_next_click_produced_it(
    service: TestClient, pages: str, page_signal: str
) -> None:
    page = open_page(service, f"{pages}/held-download.html?signal={page_signal}")
    scheduled = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "button", "Schedule export")}
    )
    assert scheduled.status_code == 200, scheduled.text
    assert not scheduled.json().get("download_updates")
    assert any(row["state"] == "progressing" for row in scheduled.json()["download_status"])
    opened = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(scheduled.json(), "button", "Open panel")}
    )
    assert opened.status_code == 200, opened.text
    assert not opened.json().get("downloads")
    [update] = opened.json()["download_updates"]
    assert update["attribution"] == "unconfirmed"
    assert update["name"] == "earlier.csv"


def test_long_unicode_suggested_names_keep_a_usable_nonoverwriting_file(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/unicode-export.html")
    result = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "link", "Export Unicode name")}
    )
    assert result.status_code == 200, result.text
    [file] = result.json()["download_updates"]
    assert file["name"].endswith(".csv")
    assert len(file["name"].encode()) <= 255
    assert service.post("/files/read", json={"path": file["path"]}).content == b"name\nPriya\n"


def test_a_file_completed_during_post_click_observation_is_in_the_returned_updates(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/download-feedback.html")
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "button", "Export while page settles")}
    )
    assert clicked.status_code == 200, clicked.text
    [download] = clicked.json()["download_updates"]
    assert download["name"] == "settled.csv"
    assert service.post("/files/read", json={"path": download["path"]}).content == b"name\nPriya\n"


def test_local_save_exports_use_task_downloads_and_keep_origin_private_storage(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/local-file-export.html")
    snapshot = page["snapshot"]
    assert isinstance(snapshot, str)
    assert "Origin-private storage available" in snapshot
    response = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "button", "Export leads CSV")}
    )
    assert response.status_code == 200, response.text
    [download] = response.json()["download_updates"]
    content = service.post("/files/read", json={"path": download["path"]})
    assert content.status_code == 200
    assert content.content == b"name\nPriya\n"
