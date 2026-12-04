"""Visual rich pointer variants retain receipt, target and scope checks."""

import pytest
from fastapi.testclient import TestClient

from tests.test_browser_pixels import OWNER
from tests.test_working_a_page import ref_of


@pytest.mark.parametrize(
    ("mode", "modifiers", "query", "result"),
    [
        ("hover", [], "?hover", "Hover menu revealed"),
        ("right", ["Shift"], "", "Context menu shift true"),
        ("double", ["Shift"], "", "Double click shift true"),
    ],
)
def test_visual_pointer_variants_produce_the_requested_page_outcome(
    service: TestClient, pages: str, mode: str, modifiers: list[str], query: str, result: str
) -> None:
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    opened = service.post(
        "/browser/navigate", json={**OWNER, "url": f"{pages}/visual-pointer.html{query}"}
    )
    assert opened.status_code == 200, opened.text
    observed = service.post("/browser/observe", json=OWNER)
    assert observed.status_code == 200, observed.text
    target = {
        **OWNER,
        "observation_id": observed.json()["observation_id"],
        "x": 80,
        "y": 70,
        "mode": mode,
        "modifiers": modifiers,
    }
    evidence = service.post("/browser/pixel-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    clicked = service.post(
        "/browser/click-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert clicked.status_code == 200, clicked.text
    assert result in clicked.json()["snapshot"]
    assert service.post("/browser/click-pixel", json=target).status_code == 409


def visual_target(service: TestClient, pages: str, query: str = "") -> dict[str, object]:
    """Observe the isolated visual fixture under a live task execution."""
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    opened = service.post(
        "/browser/navigate", json={**OWNER, "url": f"{pages}/visual-pointer.html{query}"}
    )
    assert opened.status_code == 200, opened.text
    observed = service.post("/browser/observe", json=OWNER)
    assert observed.status_code == 200, observed.text
    return {**OWNER, "observation_id": observed.json()["observation_id"], "x": 80, "y": 70}


def test_hover_coverage_prevents_visual_pointer_press(service: TestClient, pages: str) -> None:
    target = {**visual_target(service, pages, "?cover"), "mode": "right"}
    evidence = service.post("/browser/pixel-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    refused = service.post(
        "/browser/click-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert refused.status_code == 400, refused.text
    assert (
        "Wrong target clicked"
        not in service.post("/browser/snapshot", json=OWNER).json()["snapshot"]
    )


def test_a_partial_visual_double_click_is_uncertain_and_never_repeated(
    service: TestClient, pages: str
) -> None:
    target = {**visual_target(service, pages, "?partial"), "mode": "double"}
    evidence = service.post("/browser/pixel-evidence", json=target)
    result = service.post(
        "/browser/click-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert result.status_code == 504, result.text
    assert (
        "Only first click applied"
        in service.post("/browser/snapshot", json=OWNER).json()["snapshot"]
    )
    assert service.post("/browser/click-pixel", json=target).status_code == 409


def test_a_visual_click_on_a_child_follows_its_checked_related_tab(
    service: TestClient, pages: str
) -> None:
    target = {**visual_target(service, pages), "y": 245}
    evidence = service.post("/browser/pixel-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    result = service.post(
        "/browser/click-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert result.status_code == 200, result.text
    assert evidence.json()["context"]["href"] == f"{pages}/next.html"
    assert result.json()["url"] == f"{pages}/next.html"
    assert len(result.json()["new_tabs"]) == 1
    assert result.json()["new_tabs"][0]["current"] is True


def pointer_request(
    service: TestClient, pages: str, target_kind: str
) -> tuple[str, dict[str, object]]:
    """Prepare the public checked request for either supported pointer boundary."""
    if target_kind == "visual":
        target = {**visual_target(service, pages), "mode": "right"}
        evidence = service.post("/browser/pixel-evidence", json=target)
        body = {**target, "expected_evidence": evidence.json()["digest"]}
        path = "/browser/click-pixel"
    else:
        assert service.post("/tasks/claim", json=OWNER).status_code == 200
        opened = service.post(
            "/browser/navigate", json={**OWNER, "url": f"{pages}/pointer-controls.html"}
        )
        body = {**OWNER, "ref": ref_of(opened.json(), "button", "Account row"), "mode": "right"}
        path = "/browser/click"
    return path, body


@pytest.mark.parametrize("target_kind", ["visual", "numbered"])
def test_take_over_drains_a_pressed_pointer_before_returning_control(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch, target_kind: str
) -> None:
    import asyncio
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from typing import Any

    from cdp_use import CDPClient

    path, body = pointer_request(service, pages, target_kind)
    pressed, released = threading.Event(), threading.Event()
    original = CDPClient.send_raw

    async def hold_press(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        result = await original(client, method, params, session_id)
        if method == "Input.dispatchMouseEvent":
            if params.get("type") == "mousePressed":
                pressed.set()
                await asyncio.sleep(0.5)
            elif params.get("type") == "mouseReleased":
                released.set()
        return result

    monkeypatch.setattr(CDPClient, "send_raw", hold_press)
    with ThreadPoolExecutor() as pool:
        action = pool.submit(service.post, path, json=body)
        assert pressed.wait(5), "The controlled browser never pressed the pointer"
        takeover = service.post("/screen/take-over", json={"task_id": OWNER["task_id"]})
        assert takeover.status_code == 200, takeover.text
        assert released.is_set(), "Take over returned with an automation button held"
        result = action.result(timeout=5)
    # Take over drains an in-flight writer before granting human input.
    assert result.status_code in (200, 409, 503), result.text


def test_a_second_visual_press_cannot_move_to_a_new_descendant_control(
    service: TestClient, pages: str
) -> None:
    target = {**visual_target(service, pages, "?nested"), "mode": "double"}
    evidence = service.post("/browser/pixel-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    result = service.post(
        "/browser/click-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert result.status_code == 504, result.text
    snapshot = service.post("/browser/snapshot", json=OWNER).json()["snapshot"]
    assert "First click created another control" in snapshot
    assert "Wrong child activated" not in snapshot


@pytest.mark.parametrize("target_kind", ["visual", "numbered"])
def test_timeout_releases_a_pressed_pointer_before_reporting_uncertainty(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch, target_kind: str
) -> None:
    import asyncio
    from collections.abc import AsyncGenerator
    from contextlib import asynccontextmanager
    from typing import Any

    from cdp_use import CDPClient

    from cloud_computer import browser_operations

    path, body = pointer_request(service, pages, target_kind)
    original = CDPClient.send_raw
    within = browser_operations.within
    fault_deadline: asyncio.Timeout | None = None

    @asynccontextmanager
    async def expire_at_press(seconds: float) -> AsyncGenerator[None]:
        nonlocal fault_deadline
        async with within(seconds), asyncio.timeout(None) as fault_deadline:
            yield

    pressed = released = 0

    async def lose_press_reply(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        nonlocal pressed, released
        result = await original(client, method, params, session_id)
        if method == "Input.dispatchMouseEvent":
            if params.get("type") == "mousePressed":
                pressed += 1
                assert fault_deadline is not None
                fault_deadline.reschedule(asyncio.get_running_loop().time())
                await asyncio.Event().wait()
            elif params.get("type") == "mouseReleased":
                released += 1
        return result

    monkeypatch.setattr(browser_operations, "within", expire_at_press)
    monkeypatch.setattr(CDPClient, "send_raw", lose_press_reply)
    result = service.post(path, json=body)
    assert result.status_code == 504, result.text
    assert pressed == released == 1
    observed = service.post("/browser/snapshot", json=OWNER)
    assert observed.status_code == 200, observed.text
    assert pressed == 1, "Observation replayed a pointer input after its uncertain outcome"


def test_a_second_press_cannot_apply_a_changed_action_on_the_same_visual_node(
    service: TestClient, pages: str
) -> None:
    target = {**visual_target(service, pages, "?semantic"), "mode": "double"}
    evidence = service.post("/browser/pixel-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    result = service.post(
        "/browser/click-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert result.status_code == 504, result.text
    snapshot = service.post("/browser/snapshot", json=OWNER).json()["snapshot"]
    assert "View saved once" in snapshot
    assert "Wrong new action applied" not in snapshot
