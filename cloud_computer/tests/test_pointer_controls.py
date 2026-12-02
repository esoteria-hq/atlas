"""Pointer variants use the existing guarded click boundary and verify visible effects."""

import pytest
from fastapi.testclient import TestClient

from cloud_computer.human_input import Point
from tests.conftest import ASKER
from tests.test_working_a_page import open_page, ref_of


def test_hover_reveals_a_menu_without_clicking_it(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/pointer-controls.html")
    hovered = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "button", "Accounts"), "mode": "hover"}
    )
    assert hovered.status_code == 200, hovered.text
    assert "Open accounts" in hovered.json()["snapshot"]
    assert "Opened accounts" not in hovered.json()["snapshot"]
    clicked = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(hovered.json(), "button", "Open accounts")}
    )
    assert clicked.status_code == 200, clicked.text
    assert "Opened accounts" in clicked.json()["snapshot"]


@pytest.mark.parametrize(
    ("mode", "modifiers", "expected"),
    [
        ("double", [], "Editing title"),
        ("right", [], "Context menu open"),
        ("click", ["Shift"], "Selected range"),
    ],
)
def test_pointer_click_variants_reach_the_intended_control(
    service: TestClient, pages: str, mode: str, modifiers: list[str], expected: str
) -> None:
    page = open_page(service, f"{pages}/pointer-controls.html")
    result = service.post(
        "/browser/click",
        json={
            **ASKER,
            "ref": ref_of(page, "button", "Account row"),
            "mode": mode,
            "modifiers": modifiers,
        },
    )
    assert result.status_code == 200, result.text
    assert expected in result.json()["snapshot"]


def test_a_hover_overlay_cannot_redirect_the_following_click(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/pointer-controls.html?cover")
    response = service.post(
        "/browser/click",
        json={**ASKER, "ref": ref_of(page, "button", "Account row"), "mode": "right"},
    )
    assert response.status_code == 400, response.text
    assert (
        "Wrong target clicked"
        not in service.post("/browser/snapshot", json=ASKER).json()["snapshot"]
    )


def test_stop_between_pointer_move_and_press_prevents_the_click(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from typing import Any

    from cdp_use import CDPClient

    moved = threading.Event()
    send = CDPClient.send_raw

    async def delayed(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        result = await send(client, method, params, session_id)
        if method == "Input.dispatchMouseEvent" and params.get("type") == "mouseMoved":
            moved.set()
            await asyncio.sleep(0.3)
        return result

    owner = {**ASKER, "task_id": "pointer-task", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    opened = service.post(
        "/browser/navigate", json={**owner, "url": f"{pages}/pointer-controls.html"}
    )
    assert opened.status_code == 200, opened.text
    page = opened.json()
    monkeypatch.setattr(CDPClient, "send_raw", delayed)
    with ThreadPoolExecutor() as pool:
        action = pool.submit(
            service.post,
            "/browser/click",
            json={**owner, "ref": ref_of(page, "button", "Account row"), "mode": "right"},
        )
        assert moved.wait(5), "The browser did not reach the controlled transport delay."
        assert service.post("/tasks/stop", json=owner).status_code == 200
        result = action.result(timeout=5)
    assert result.status_code in (409, 503), result.text
    resumed = {**owner, "epoch": 2}
    assert service.post("/tasks/claim", json=resumed).status_code == 200
    assert (
        "Context menu open"
        not in service.post("/browser/snapshot", json=resumed).json()["snapshot"]
    )


def test_a_control_made_transparent_after_observation_refuses_pointer_input(
    service: TestClient, pages: str, page_signal: str
) -> None:
    from tests.conftest import apply_page_change

    page = open_page(service, f"{pages}/pointer-controls.html?change={page_signal}")
    apply_page_change(pages, page_signal)
    response = service.post(
        "/browser/click",
        json={**ASKER, "ref": ref_of(page, "button", "Account row"), "mode": "right"},
    )
    assert response.status_code == 400, response.text
    observed = service.post("/browser/snapshot", json=ASKER)
    assert "Context menu open" not in observed.json()["snapshot"]


def test_a_click_whose_target_a_menu_covered_on_the_way_is_refused_not_scripted(
    service: TestClient, pages: str
) -> None:
    # Re-review of PR #261, seen live: a hover menu the glide opened covered "Download report",
    # and the click went as a script's click (isTrusted false) on the covered button.
    page = open_page(service, f"{pages}/hover-menu.html")

    result = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "button", "Download report")}
    )

    assert result.status_code == 400, result.text
    assert "moved or became covered" in result.json()["error"]
    observed = service.post("/browser/snapshot", json=ASKER).json()["snapshot"]
    assert "Nothing pressed" in observed


def test_a_click_on_a_target_covered_before_the_pointer_moves_is_refused_not_scripted(
    service: TestClient, pages: str
) -> None:
    # Third review of PR #261: a badge over the middle of the button sent the click as a
    # script's click (isTrusted false).
    page = open_page(service, f"{pages}/partly-covered.html")

    result = service.post(
        "/browser/click", json={**ASKER, "ref": ref_of(page, "button", "Download report")}
    )

    assert result.status_code == 400, result.text
    observed = service.post("/browser/snapshot", json=ASKER).json()["snapshot"]
    assert "Nothing pressed" in observed


@pytest.mark.parametrize(
    ("mode", "modifiers", "expected"),
    [
        ("double", [], "Editing title"),
        ("right", [], "Context menu open"),
        ("click", ["Shift"], "Selected range"),
    ],
)
def test_a_menu_the_pointer_passes_over_on_its_way_does_not_stop_the_click(
    service: TestClient,
    pages: str,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    modifiers: list[str],
    expected: str,
) -> None:
    # The glide starts on the Accounts button, whose hover opens a menu above the target and
    # pushes it down: a person sees the row move and points at where it went.
    def on_the_menu(_page: str, _target: tuple[float, float], _rand: object = None) -> Point:
        return (30.0, 18.0)

    monkeypatch.setattr("cloud_computer.pointer_events.resting_on", on_the_menu)
    page = open_page(service, f"{pages}/pointer-controls.html")
    result = service.post(
        "/browser/click",
        json={
            **ASKER,
            "ref": ref_of(page, "button", "Account row"),
            "mode": mode,
            "modifiers": modifiers,
        },
    )
    assert result.status_code == 200, result.text
    assert expected in result.json()["snapshot"]
    assert "Open accounts" in result.json()["snapshot"]
