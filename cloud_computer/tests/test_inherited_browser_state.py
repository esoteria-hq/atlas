"""Effective disabled state includes the original control's composed ARIA ancestors."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.conftest import ASKER, apply_page_change, service_on
from tests.test_working_a_page import open_page, ref_of


@pytest.fixture
def service(data_dir: Path) -> Iterator[TestClient]:
    with service_on(data_dir, give_up_after=10) as client:
        yield client


@pytest.mark.parametrize("query", ["inherited-disabled", "inherited-disabled&shadow"])
@pytest.mark.parametrize(("state", "matched"), [("disabled", True), ("enabled", False)])
def test_waits_observe_inherited_disabled_state_across_open_roots(
    service: TestClient, pages: str, page_signal: str, query: str, state: str, matched: bool
) -> None:
    page = open_page(service, f"{pages}/desired-state.html?{query}&change={page_signal}")
    ref = ref_of(page, "checkbox", "Include archived")
    apply_page_change(pages, page_signal)
    result = service.post(
        "/browser/wait", json={**ASKER, "ref": ref, "timeout": 0.1, "state": state}
    )
    assert result.status_code == 200, result.text
    assert result.json()["wait"]["matched"] is matched


@pytest.mark.parametrize("query", ["inherited-disabled", "inherited-disabled&shadow"])
def test_desired_state_refuses_an_inherited_disabled_control_before_input(
    service: TestClient, pages: str, page_signal: str, query: str
) -> None:
    page = open_page(service, f"{pages}/desired-state.html?{query}&change={page_signal}")
    ref = ref_of(page, "checkbox", "Include archived")
    apply_page_change(pages, page_signal)
    refused = service.post("/browser/click", json={**ASKER, "ref": ref, "checked": True})
    assert refused.status_code == 400, refused.text
    observed = service.post("/browser/snapshot", json=ASKER)
    assert observed.status_code == 200, observed.text
    assert "Changes: 0" in observed.json()["snapshot"]
    assert "Changes: 1" not in observed.json()["snapshot"]


def test_native_first_legend_exception_remains_actionable(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/desired-state.html")
    ref = ref_of(page, "checkbox", "Legend choice")
    enabled = service.post(
        "/browser/wait", json={**ASKER, "ref": ref, "timeout": 0.1, "state": "enabled"}
    )
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["wait"]["matched"] is True
    clicked = service.post("/browser/click", json={**ASKER, "ref": ref, "checked": True})
    assert clicked.status_code == 200, clicked.text
    observed = service.post("/browser/snapshot", json=ASKER)
    assert observed.status_code == 200, observed.text
    assert "Changes: 1" in observed.json()["snapshot"]
