"""Task-owned attachments are selected as a whole and verified without submitting a form."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import ASKER
from tests.test_working_a_page import open_page, ref_of


def test_multiple_files_with_the_same_name_can_be_attached_and_cleared(
    service: TestClient, pages: str, data_dir: Path
) -> None:
    paths: list[str] = []
    for folder, words in [("first", "first version"), ("second", "second version")]:
        file = data_dir / "work" / folder / "report.txt"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(words)
        paths.append(str(file))
    page = open_page(service, f"{pages}/attachments.html")
    body = {**ASKER, "ref": ref_of(page, "file", "Attachments")}
    result = service.post("/browser/upload", json={**body, "paths": paths})
    assert result.status_code == 200, result.text
    assert result.json()["control"]["selected"] == ["report.txt", "report.txt"]
    assert result.json()["control"]["matches"] is True
    assert "first version / second version" in result.json()["snapshot"]
    assert "Not submitted" in result.json()["snapshot"]
    cleared = service.post("/browser/upload", json={**body, "paths": []})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["control"]["selected"] == []
    assert cleared.json()["control"]["matches"] is True


def test_a_foreign_file_refuses_the_entire_attachment_set(
    service: TestClient, pages: str, data_dir: Path
) -> None:
    file = data_dir / "work" / "safe.txt"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("allowed")
    page = open_page(service, f"{pages}/attachments.html")
    result = service.post(
        "/browser/upload",
        json={
            **ASKER,
            "ref": ref_of(page, "file", "Attachments"),
            "paths": [str(file), "/etc/hosts"],
        },
    )
    assert result.status_code == 404, result.text
    observed = service.post("/browser/snapshot", json=ASKER)
    assert "No files selected" in observed.json()["snapshot"]


def test_a_single_file_control_refuses_multiple_files_without_changing_it(
    service: TestClient, pages: str, data_dir: Path
) -> None:
    file = data_dir / "work" / "safe.txt"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("allowed")
    page = open_page(service, f"{pages}/form.html")
    result = service.post(
        "/browser/upload",
        json={**ASKER, "ref": ref_of(page, "file", "Attachment"), "paths": [str(file), str(file)]},
    )
    assert result.status_code == 400, result.text
    observed = service.post("/browser/snapshot", json=ASKER)
    assert "No file chosen" in observed.json()["snapshot"]


def test_selected_immutable_bytes_survive_until_the_website_reads_them_later(
    service: TestClient, pages: str, data_dir: Path
) -> None:
    file = data_dir / "work" / "version.txt"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("Selected version")
    page = open_page(service, f"{pages}/attachments.html")
    selected = service.post(
        "/browser/upload",
        json={**ASKER, "ref": ref_of(page, "file", "Attachments"), "paths": [str(file)]},
    )
    assert selected.status_code == 200, selected.text
    file.write_text("Later replacement")
    result = service.post(
        "/browser/click",
        json={**ASKER, "ref": ref_of(selected.json(), "button", "Read selected files later")},
    )
    assert result.status_code == 200, result.text
    assert "Selected version" in result.json()["snapshot"]
    assert "Later replacement" not in result.json()["snapshot"]
    assert "NotFoundError" not in result.json()["snapshot"]
