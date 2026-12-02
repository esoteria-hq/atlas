"""An action follows its related new tab while ambiguous popups remain inspectable."""

import asyncio
import json
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from cdp_use import CDPClient
from fastapi.testclient import TestClient

from tests.conftest import ASKER, service_on
from tests.test_working_a_page import open_page, ref_of


@pytest.fixture
def service(tmp_path: Path) -> Iterator[TestClient]:
    """Normal multi-tab startup shares the existing ten-second compatibility-test deadline."""
    preferences = tmp_path / "browser-profile" / "Default" / "Preferences"
    preferences.parent.mkdir(parents=True)
    preferences.write_text(
        json.dumps({"profile": {"default_content_setting_values": {"popups": 1}}})
    )
    with service_on(tmp_path, give_up_after=10) as client:
        yield client


def test_target_blank_click_returns_the_related_new_page(service: TestClient, pages: str) -> None:
    opened = open_page(service, f"{pages}/form.html")
    clicked = service.post(
        "/browser/click",
        json={
            **ASKER,
            "ref": ref_of(opened, "link", "Open pricing in a new tab"),
        },
    )
    assert clicked.status_code == 200, clicked.text
    result = clicked.json()
    assert result["url"] == f"{pages}/pricing.html"
    assert result["title"] == "Acme pricing"
    [related] = result["new_tabs"]
    assert related["current"] is True and related["url"] == result["url"]


def test_a_delayed_new_tab_is_followed_without_clicking_again(
    service: TestClient, pages: str
) -> None:
    opened = open_page(service, f"{pages}/tab-workflows.html")
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "button", "Delayed report")}
    )
    assert clicked.status_code == 200, clicked.text
    assert clicked.json()["url"] == f"{pages}/pricing.html?delayed"
    tabs = service.post("/browser/tabs", json={**ASKER, "action": "list"})
    assert tabs.status_code == 200, tabs.text
    assert len([tab for tab in tabs.json()["tabs"] if "?delayed" in tab["url"]]) == 1


def test_checked_link_is_followed_instead_of_its_simultaneous_popup(
    service: TestClient, pages: str
) -> None:
    opened = open_page(service, f"{pages}/tab-workflows.html")
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "link", "Report with popup")}
    )
    assert clicked.status_code == 200, clicked.text
    result = clicked.json()
    assert result["url"] == f"{pages}/pricing.html?related"
    assert len(result["new_tabs"]) == 2
    assert sum(tab["current"] for tab in result["new_tabs"]) == 1
    assert all(not tab["current"] for tab in result["new_tabs"] if "?advert" in tab["url"])


def test_ambiguous_tabs_are_reported_without_guessing_the_working_page(
    service: TestClient, pages: str
) -> None:
    opened = open_page(service, f"{pages}/tab-workflows.html")
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "button", "Open both reports")}
    )
    assert clicked.status_code == 200, clicked.text
    result = clicked.json()
    assert result["url"] == f"{pages}/tab-workflows.html"
    assert len(result["new_tabs"]) == 2
    assert all(not tab["current"] for tab in result["new_tabs"])
    assert "inspect" in result["tab_notice"]


def test_a_blocked_intended_tab_never_turns_its_ad_into_the_working_page(
    tmp_path: Path, pages: str
) -> None:
    with service_on(tmp_path, give_up_after=10) as service:
        opened = open_page(service, f"{pages}/tab-workflows.html")
        clicked = service.post(
            "/browser/click", json={**ASKER, "ref": ref_of(opened, "link", "Report with popup")}
        )
        assert clicked.status_code == 200, clicked.text
        result = clicked.json()
        assert result["url"] == f"{pages}/tab-workflows.html"
        assert result["new_tabs"] and all(not tab["current"] for tab in result["new_tabs"])
        assert "inspect" in result["tab_notice"]


def test_an_unrelated_popup_during_a_click_is_reported_without_following(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = open_page(service, f"{pages}/tab-workflows.html")
    send = CDPClient.send_raw
    injected = False

    async def independent_popup(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        nonlocal injected
        result = await send(client, method, params, session_id)
        if (
            method == "Input.dispatchMouseEvent"
            and params.get("type") == "mouseReleased"
            and not injected
        ):
            injected = True
            await send(
                client,
                "Runtime.evaluate",
                {
                    "expression": "setTimeout(() => window.open('/next.html?unrelated'), 30)",
                    "returnByValue": True,
                    "userGesture": False,
                },
                session_id,
            )
        return result

    monkeypatch.setattr(CDPClient, "send_raw", independent_popup)
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "button", "Ordinary control")}
    )
    assert clicked.status_code == 200, clicked.text
    assert injected
    assert clicked.json()["url"] == f"{pages}/tab-workflows.html"
    assert "Observed ordinary click" in clicked.json()["snapshot"]


def test_related_tab_redirects_are_observed_without_repeating_input(
    service: TestClient, pages: str
) -> None:
    opened = open_page(service, f"{pages}/tab-workflows.html")
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "link", "Redirected report")}
    )
    assert clicked.status_code == 200, clicked.text
    assert clicked.json()["url"] == f"{pages}/pricing.html?redirected"
    assert len(clicked.json()["new_tabs"]) == 1


def test_following_a_report_preserves_an_existing_parked_page(
    service: TestClient, pages: str
) -> None:
    from tests.test_park import filled, park, send_parked

    _, send = filled(service, pages)
    pending = park(service, send)
    opened = open_page(service, f"{pages}/form.html")
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(opened, "link", "Open pricing in a new tab")}
    )
    assert clicked.status_code == 200, clicked.text
    assert clicked.json()["title"] == "Acme pricing"
    assert send_parked(service, pending)["outcome"] == "sent"


def test_a_related_report_remains_workable_when_its_opener_closes(
    service: TestClient, pages: str
) -> None:
    original = open_page(service, f"{pages}/tab-workflows.html")
    opened = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(original, "link", "Open child workflow")}
    )
    assert opened.status_code == 200, opened.text
    clicked = service.post(
        "/browser/click",
        json={**ASKER, "ref": ref_of(opened.json(), "button", "Report and close this tab")},
    )
    assert clicked.status_code == 200, clicked.text
    assert clicked.json()["url"] == f"{pages}/pricing.html?openerclosed"
    tabs = service.post("/browser/tabs", json={**ASKER, "action": "list"})
    assert tabs.status_code == 200, tabs.text
    assert not any(tab["url"] == f"{pages}/tab-workflows.html?child" for tab in tabs.json()["tabs"])


def test_stop_cancels_new_tab_following_without_replaying_the_click(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = {**ASKER, "task_id": "stop-tab-follow", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    opened = service.post("/browser/navigate", json={**owner, "url": f"{pages}/form.html"})
    assert opened.status_code == 200, opened.text
    released, finish = threading.Event(), threading.Event()
    send = CDPClient.send_raw

    async def gate_after_click(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        result = await send(client, method, params, session_id)
        if method == "Input.dispatchMouseEvent" and params.get("type") == "mouseReleased":
            released.set()
            await asyncio.to_thread(finish.wait, 5)
        return result

    monkeypatch.setattr(CDPClient, "send_raw", gate_after_click)
    with ThreadPoolExecutor(max_workers=1) as worker:
        clicking = worker.submit(
            service.post,
            "/browser/click",
            json={**owner, "ref": ref_of(opened.json(), "link", "Open pricing in a new tab")},
        )
        try:
            assert released.wait(5)
            assert service.post("/tasks/stop", json=owner).status_code == 200
        finally:
            finish.set()
        assert clicking.result(timeout=5).status_code != 200
    resumed = {**owner, "epoch": 2}
    assert service.post("/tasks/claim", json=resumed).status_code == 200
    observed = service.post("/browser/snapshot", json=resumed)
    assert observed.status_code == 200, observed.text
    assert observed.json()["url"] == f"{pages}/form.html"
    tabs = service.post("/browser/tabs", json={**resumed, "action": "list"})
    assert len([tab for tab in tabs.json()["tabs"] if tab["url"] == f"{pages}/pricing.html"]) == 1


def test_computed_destination_prefix_cannot_authorize_an_independent_popup(
    service: TestClient, pages: str
) -> None:
    opened = open_page(service, f"{pages}/computed-tab.html")
    clicked = service.post(
        "/browser/click",
        json={**ASKER, "ref": ref_of(opened, "button", "Open computed report")},
    )
    assert clicked.status_code == 200, clicked.text
    result = clicked.json()
    assert result["url"] == f"{pages}/computed-tab.html"
    assert len(result["new_tabs"]) == 2
    assert all(not tab["current"] for tab in result["new_tabs"])
    assert "inspect" in result["tab_notice"]


def test_native_link_uses_its_document_base_url(service: TestClient, pages: str) -> None:
    opened = open_page(service, f"{pages}/base-tab.html")
    clicked = service.post(
        "/browser/click",
        json={**ASKER, "ref": ref_of(opened, "link", "Open relative report")},
    )
    assert clicked.status_code == 200, clicked.text
    result = clicked.json()
    assert result["url"] == f"{pages}/portal/report.html"
    [related] = result["new_tabs"]
    assert related["current"] is True
