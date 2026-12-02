"""Atomic visual paths operate actual canvas/slider controls under one observation."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.conftest import service_on
from tests.test_browser_pixels import OWNER


@pytest.fixture
def service(data_dir: Path) -> Iterator[TestClient]:
    with service_on(data_dir, give_up_after=10) as client:
        yield client


def gesture(
    service: TestClient, pages: str, points: list[dict[str, int]], query: str = ""
) -> dict[str, object]:
    """Obtain an actual one-use receipt for an isolated supported gesture control."""
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    opened = service.post(
        "/browser/navigate", json={**OWNER, "url": f"{pages}/visual-gestures.html{query}"}
    )
    assert opened.status_code == 200, opened.text
    observed = service.post("/browser/observe", json=OWNER)
    assert observed.status_code == 200, observed.text
    return {
        **OWNER,
        "observation_id": observed.json()["observation_id"],
        "path": points,
        "duration": 0.1,
    }


@pytest.mark.parametrize(
    ("points", "expected"),
    [
        (
            [{"x": 40, "y": 40}, {"x": 110, "y": 90}, {"x": 200, "y": 60}],
            "Canvas stroke verified, released",
        ),
        (
            [{"x": 170, "y": 225}, {"x": 230, "y": 225}, {"x": 300, "y": 225}],
            "Native threshold 96, released",
        ),
        (
            [{"x": 170, "y": 285}, {"x": 230, "y": 285}, {"x": 290, "y": 285}],
            "Custom threshold 90, released",
        ),
        (
            [{"x": 170, "y": 525}, {"x": 230, "y": 525}, {"x": 290, "y": 525}],
            "Shadow threshold 90, released",
        ),
        (
            [{"x": 170, "y": 635}, {"x": 230, "y": 635}, {"x": 290, "y": 635}],
            "Moving thumb threshold 90, released",
        ),
    ],
)
def test_visual_paths_change_the_actual_canvas_or_slider_state(
    service: TestClient, pages: str, points: list[dict[str, int]], expected: str
) -> None:
    target = gesture(service, pages, points)
    evidence = service.post("/browser/gesture-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    assert evidence.json()["context"]["url"] == f"{pages}/visual-gestures.html"
    assert evidence.json()["context"]["title"] == "Visual gesture outcomes"
    moved = service.post(
        "/browser/drag-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert moved.status_code == 200, moved.text
    assert expected in moved.json()["snapshot"]
    assert "Presses: 1" in moved.json()["snapshot"]
    assert service.post("/browser/drag-pixel", json=target).status_code == 409


def test_a_path_leaving_its_supported_control_refuses_before_pressing(
    service: TestClient, pages: str
) -> None:
    target = gesture(service, pages, [{"x": 40, "y": 40}, {"x": 100, "y": 360}])
    evidence = service.post("/browser/gesture-evidence", json=target)
    assert evidence.status_code == 400, evidence.text
    snapshot = service.post("/browser/snapshot", json=OWNER).json()["snapshot"]
    assert "Presses: 0" in snapshot
    assert "No gesture" in snapshot


def test_a_changed_path_cannot_reuse_checked_gesture_evidence(
    service: TestClient, pages: str
) -> None:
    target = gesture(service, pages, [{"x": 40, "y": 40}, {"x": 110, "y": 90}])
    evidence = service.post("/browser/gesture-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    changed = {**target, "path": [{"x": 40, "y": 40}, {"x": 200, "y": 60}]}
    moved = service.post(
        "/browser/drag-pixel", json={**changed, "expected_evidence": evidence.json()["digest"]}
    )
    assert moved.status_code == 409, moved.text
    assert "Presses: 0" in service.post("/browser/snapshot", json=OWNER).json()["snapshot"]


@pytest.mark.parametrize(
    ("points", "query"),
    [
        ([{"x": 170, "y": 225}, {"x": 300, "y": 225}], "?resize"),
        ([{"x": 40, "y": 40}, {"x": 200, "y": 60}], "?repaint"),
        ([{"x": 40, "y": 40}, {"x": 200, "y": 60}], "?classifier"),
    ],
)
def test_hover_cannot_change_native_geometry_or_opaque_canvas_authority(
    service: TestClient, pages: str, points: list[dict[str, int]], query: str
) -> None:
    target = gesture(service, pages, points, query)
    evidence = service.post("/browser/gesture-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    moved = service.post(
        "/browser/drag-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert moved.status_code == 409, moved.text
    assert "Presses: 0" in service.post("/browser/snapshot", json=OWNER).json()["snapshot"]


def test_native_hover_never_extends_the_original_receipt_expiry(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time
    from types import SimpleNamespace
    from typing import Any

    from cdp_use import CDPClient

    from cloud_computer import browser_pixels

    target = gesture(service, pages, [{"x": 170, "y": 225}, {"x": 300, "y": 225}])
    evidence = service.post("/browser/gesture-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    original = CDPClient.send_raw
    expired = time.monotonic() + 31

    async def expire_after_hover(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        result = await original(client, method, params, session_id)
        if method == "Input.dispatchMouseEvent" and params.get("type") == "mouseMoved":
            monkeypatch.setattr(browser_pixels, "time", SimpleNamespace(monotonic=lambda: expired))
        return result

    monkeypatch.setattr(CDPClient, "send_raw", expire_after_hover)
    moved = service.post(
        "/browser/drag-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert moved.status_code == 409, moved.text
    assert "expired" in moved.json()["error"]
    assert "Presses: 0" in service.post("/browser/snapshot", json=OWNER).json()["snapshot"]


def test_a_replaced_document_cannot_reuse_a_gesture_receipt(
    service: TestClient, pages: str
) -> None:
    target = gesture(service, pages, [{"x": 40, "y": 40}, {"x": 200, "y": 60}])
    evidence = service.post("/browser/gesture-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    refreshed = service.post("/browser/history", json={**OWNER, "action": "refresh"})
    assert refreshed.status_code == 200, refreshed.text
    moved = service.post(
        "/browser/drag-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert moved.status_code == 409, moved.text
    assert "Presses: 0" in service.post("/browser/snapshot", json=OWNER).json()["snapshot"]


@pytest.mark.parametrize(
    "invalid",
    [
        {"path": [{"x": 1, "y": 1}]},
        {"path": [{"x": 1, "y": 1}] * 33},
        {"path": [{"x": True, "y": 1}, {"x": 2, "y": 2}]},
        {"path": [{"x": 1, "y": -1}, {"x": 2, "y": 2}]},
        {"duration": 4},
        {"duration": True},
        {"duration": "0.3"},
    ],
)
def test_gesture_shape_and_time_bounds_refuse_before_task_admission(
    service: TestClient, invalid: dict[str, object]
) -> None:
    body = {
        **OWNER,
        "observation_id": "unallocated",
        "path": [{"x": 1, "y": 1}, {"x": 2, "y": 2}],
        **invalid,
    }
    for endpoint in ("/browser/gesture-evidence", "/browser/drag-pixel"):
        refused = service.post(endpoint, json=body)
        assert refused.status_code == 422, refused.text


def test_timeout_during_a_drag_releases_once_and_sends_no_later_movement(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from collections.abc import AsyncGenerator
    from contextlib import asynccontextmanager
    from typing import Any

    from cdp_use import CDPClient

    from cloud_computer import browser_operations

    original = CDPClient.send_raw
    within = browser_operations.within
    fault_deadline: asyncio.Timeout | None = None

    @asynccontextmanager
    async def expire_at_movement(seconds: float) -> AsyncGenerator[None]:
        nonlocal fault_deadline
        async with within(seconds), asyncio.timeout(None) as fault_deadline:
            yield

    moves: list[tuple[float, float]] = []
    released = 0

    async def lose_movement_reply(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        nonlocal released
        result = await original(client, method, params, session_id)
        if method == "Input.dispatchMouseEvent":
            if params.get("type") == "mouseMoved" and params.get("buttons") == 1:
                moves.append((params["x"], params["y"]))
                assert fault_deadline is not None
                fault_deadline.reschedule(asyncio.get_running_loop().time())
                await asyncio.Event().wait()
            if params.get("type") == "mouseReleased":
                released += 1
        return result

    with service_on(data_dir, give_up_after=10) as service:
        target = gesture(
            service, pages, [{"x": 40, "y": 40}, {"x": 110, "y": 90}, {"x": 200, "y": 60}]
        )
        evidence = service.post("/browser/gesture-evidence", json=target)
        assert evidence.status_code == 200, evidence.text
        monkeypatch.setattr(browser_operations, "within", expire_at_movement)
        monkeypatch.setattr(CDPClient, "send_raw", lose_movement_reply)
        moved = service.post(
            "/browser/drag-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
        )
        assert moved.status_code == 504, moved.text
        assert moves == [(110, 90)], "The timeout must reach the injected held movement"
        assert released == 1
        assert service.post("/browser/snapshot", json=OWNER).status_code == 200
        assert moves == [(110, 90)]


def test_stop_during_a_drag_prevents_remaining_movement(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from typing import Any

    from cdp_use import CDPClient

    target = gesture(service, pages, [{"x": 40, "y": 40}, {"x": 110, "y": 90}, {"x": 200, "y": 60}])
    evidence = service.post("/browser/gesture-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    entered = threading.Event()
    original = CDPClient.send_raw
    moves: list[tuple[float, float]] = []

    async def pause_after_movement(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        result = await original(client, method, params, session_id)
        if (
            method == "Input.dispatchMouseEvent"
            and params.get("type") == "mouseMoved"
            and params.get("buttons") == 1
        ):
            moves.append((params["x"], params["y"]))
            entered.set()
            await asyncio.sleep(0.4)
        return result

    monkeypatch.setattr(CDPClient, "send_raw", pause_after_movement)
    with ThreadPoolExecutor() as pool:
        action = pool.submit(
            service.post,
            "/browser/drag-pixel",
            json={**target, "expected_evidence": evidence.json()["digest"]},
        )
        assert entered.wait(5), "The controlled browser never reached a held movement"
        assert service.post("/tasks/stop", json=OWNER).status_code == 200
        result = action.result(timeout=5)
    assert result.status_code in (409, 503, 504), result.text
    assert moves == [(110, 90)]


@pytest.mark.parametrize("kind", ["native", "custom"])
def test_disabled_gesture_controls_refuse_before_any_press(
    service: TestClient, pages: str, kind: str
) -> None:
    y = 225 if kind == "native" else 285
    target = gesture(service, pages, [{"x": 170, "y": y}, {"x": 290, "y": y}], f"?disabled-{kind}")
    evidence = service.post("/browser/gesture-evidence", json=target)
    assert evidence.status_code == 400, evidence.text
    assert "Presses: 0" in service.post("/browser/snapshot", json=OWNER).json()["snapshot"]


def test_native_hover_cannot_bypass_a_new_private_field(
    service: TestClient,
    pages: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import logging
    from typing import Any

    from cdp_use import CDPClient

    target = gesture(service, pages, [{"x": 170, "y": 225}, {"x": 290, "y": 225}], "?private")
    evidence = service.post("/browser/gesture-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    original = CDPClient.send_raw
    pressed = 0

    async def observe_input(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        nonlocal pressed
        if method == "Input.dispatchMouseEvent" and params.get("type") == "mousePressed":
            pressed += 1
        return await original(client, method, params, session_id)

    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(CDPClient, "send_raw", observe_input)
    moved = service.post(
        "/browser/drag-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert moved.status_code == 409, moved.text
    assert pressed == 0
    assert "gesture-private-729" not in moved.text
    assert all("gesture-private-729" not in record.getMessage() for record in caplog.records)


def test_native_continuation_uses_chromes_actual_hit_not_page_owned_hit_methods(
    service: TestClient, pages: str
) -> None:
    target = gesture(service, pages, [{"x": 170, "y": 225}, {"x": 290, "y": 225}], "?native-cover")
    evidence = service.post("/browser/gesture-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    moved = service.post(
        "/browser/drag-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert moved.status_code == 400, moved.text
    snapshot = service.post("/browser/snapshot", json=OWNER).json()["snapshot"]
    assert "Presses: 0" in snapshot
    assert "Wrong control activated" not in snapshot


@pytest.mark.parametrize(
    ("query", "y"), [("?aria-cover", 285), ("?thumb-cover", 635), ("?replace-thumb", 635)]
)
def test_a_covered_or_replaced_original_slider_stops_before_the_next_move(
    service: TestClient, pages: str, query: str, y: int
) -> None:
    target = gesture(
        service, pages, [{"x": 170, "y": y}, {"x": 230, "y": y}, {"x": 290, "y": y}], query
    )
    evidence = service.post("/browser/gesture-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    moved = service.post(
        "/browser/drag-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert moved.status_code == 504, moved.text
    snapshot = service.post("/browser/snapshot", json=OWNER)
    assert snapshot.status_code == 200, snapshot.text
    assert "Held moves: 1" in snapshot.json()["snapshot"]
    assert "Presses: 1" in snapshot.json()["snapshot"]


@pytest.mark.parametrize("kind", ["click", "drag"])
def test_lost_initial_hover_reply_invalidates_the_original_visual_receipt(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    import asyncio
    from typing import Any

    from cdp_use import CDPClient

    original = CDPClient.send_raw
    presses = 0

    async def lost_hover(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        nonlocal presses
        result = await original(client, method, params, session_id)
        if method == "Input.dispatchMouseEvent":
            if params.get("type") == "mousePressed":
                presses += 1
            if params.get("type") == "mouseMoved" and not params.get("buttons"):
                await asyncio.Event().wait()
        return result

    with service_on(data_dir, give_up_after=3) as service:
        target = gesture(service, pages, [{"x": 40, "y": 40}, {"x": 110, "y": 90}])
        if kind == "click":
            target.pop("path")
            target.pop("duration")
            target.update({"x": 40, "y": 40, "mode": "double"})
        endpoint = "/browser/gesture-evidence" if kind == "drag" else "/browser/pixel-evidence"
        evidence = service.post(endpoint, json=target)
        assert evidence.status_code == 200, evidence.text
        monkeypatch.setattr(CDPClient, "send_raw", lost_hover)
        action = "/browser/drag-pixel" if kind == "drag" else "/browser/click-pixel"
        moved = service.post(
            action, json={**target, "expected_evidence": evidence.json()["digest"]}
        )
        assert moved.status_code == 504, moved.text
        assert presses == 0
        monkeypatch.setattr(CDPClient, "send_raw", original)
        reused = service.post(endpoint, json=target)
        assert reused.status_code == 409, reused.text


def test_a_thumb_track_cannot_admit_an_unrelated_interactive_peer(
    service: TestClient, pages: str
) -> None:
    target = gesture(
        service,
        pages,
        [{"x": 170, "y": 635}, {"x": 230, "y": 635}, {"x": 290, "y": 635}],
        "?peer-radio",
    )
    refused = service.post("/browser/gesture-evidence", json=target)
    assert refused.status_code == 400, refused.text
    assert "Presses: 0" in service.post("/browser/snapshot", json=OWNER).json()["snapshot"]
