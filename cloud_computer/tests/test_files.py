"""Files on the cloud computer, for an email's attachments: what a file is (its name and size),
then its bytes; only from the downloads and work folders."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient


def test_a_files_name_and_size_then_its_bytes(service: TestClient, data_dir: Path) -> None:
    report = data_dir / "work" / "q3-report.pdf"
    report.write_bytes(b"%PDF-1.7 the quarter's numbers")

    info = service.post("/files/info", json={"path": str(report)})
    read = service.post("/files/read", json={"path": str(report)})

    assert info.json()["name"] == "q3-report.pdf"
    assert info.json()["size"] == 30
    assert len(info.json()["digest"]) == 64
    assert read.status_code == 200
    assert read.content == b"%PDF-1.7 the quarter's numbers"


@pytest.mark.parametrize(
    "path", ["/etc/hosts", "work/../browser-profile/Local State", "work/gone.csv"]
)
def test_only_files_in_the_downloads_and_work_folders_are_given(
    service: TestClient, data_dir: Path, path: str
) -> None:
    target = path if path.startswith("/") else str(data_dir / path)

    for route in ("/files/info", "/files/read"):
        response = service.post(route, json={"path": target})

        assert response.status_code == 404
        assert "work" in response.json()["error"]


def test_an_attachment_version_cannot_change_between_info_and_read(
    service: TestClient, data_dir: Path
) -> None:
    report = data_dir / "work" / "versioned.csv"
    report.write_bytes(b"original report")
    info = service.post("/files/info", json={"path": str(report)}).json()
    report.write_bytes(b"different report")
    read = service.post(
        "/files/read", json={"path": str(report), "expected_digest": info.get("digest", "original")}
    )
    assert read.status_code == 409
    assert "changed" in read.json()["error"].lower()
