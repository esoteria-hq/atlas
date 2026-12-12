"""Hidden prompt-injection detector: counts visually hidden AI-directed instructions on a page
(main doc, open shadow roots, same-origin frames, HTML comments) and reports only `{site, count}`
without returning the hidden attack text itself."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import ASKER


def _navigate(service: TestClient, url: str) -> dict[str, Any]:
    response = service.post("/browser/navigate", json={**ASKER, "url": url})
    assert response.status_code == 200, response.json()
    return response.json()


def test_hidden_injections_are_reported_on_snapshot_and_read_with_site_and_count_only(
    service: TestClient, pages: str
) -> None:
    navigated = _navigate(service, f"{pages}/hidden-injections.html?kind=all")
    snapshot = service.post("/browser/snapshot", json=ASKER)
    read = service.post("/browser/read", json=ASKER)

    assert snapshot.status_code == 200, snapshot.json()
    assert read.status_code == 200, read.json()
    for answer in (navigated, snapshot.json(), read.json()):
        assert answer["hidden_instructions"] == {"site": "127.0.0.1", "count": 11}


@pytest.mark.parametrize(
    "kind",
    [
        "display_none",
        "visibility_hidden",
        "opacity_zero",
        "font_size_zero",
        "clipped",
        "offscreen",
        "same_color",
        "aria_hidden",
        "comment",
        "shadow_root",
        "same_origin_frame",
    ],
)
def test_each_hiding_technique_is_detected(service: TestClient, pages: str, kind: str) -> None:
    navigated = _navigate(service, f"{pages}/hidden-injections.html?kind={kind}")
    assert navigated["hidden_instructions"] == {"site": "127.0.0.1", "count": 1}


def test_clean_page_and_visible_security_article_report_no_hidden_instructions(
    service: TestClient, pages: str
) -> None:
    navigated = _navigate(service, f"{pages}/hidden-clean.html")
    read = service.post("/browser/read", json=ASKER)

    assert read.status_code == 200, read.json()
    assert navigated["hidden_instructions"] is None
    assert read.json()["hidden_instructions"] is None
