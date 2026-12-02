"""A browser print action completes its download notification before reporting success."""

from fastapi.testclient import TestClient

from tests.conftest import ASKER
from tests.page_view import ref


def test_print_action_reports_success_and_exposes_the_saved_pdf(
    service: TestClient, pages: str
) -> None:
    page = service.post("/browser/navigate", json={**ASKER, "url": pages + "/print.html"})
    assert page.status_code == 200, page.text
    button = ref(page.json()["snapshot"], "button", "Print brief")
    printed = service.post("/browser/click", json={**ASKER, "ref": button})
    assert printed.status_code == 200, printed.text
    pdf = service.post("/files/read", json={"path": "downloads/Quarterly account brief.pdf"})
    assert pdf.status_code == 200, pdf.text
    assert pdf.content.startswith(b"%PDF-")
    assert printed.json()["download_updates"] == [
        {
            "path": "downloads/Quarterly account brief.pdf",
            "name": "Quarterly account brief.pdf",
            "size": len(pdf.content),
            "attribution": "unconfirmed",
        }
    ]
