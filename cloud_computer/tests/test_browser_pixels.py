"""Visual browser controls through the authenticated service with real Chrome."""

import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from cloud_computer import browser_pixels
from tests.conftest import apply_page_change

OWNER = {"session_id": "pixels", "trigger": "chat", "task_id": "pixel-task", "epoch": 1}


def test_click_a_canvas_control_from_a_browser_observation(service: TestClient, pages: str) -> None:
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    opened = service.post("/browser/navigate", json={**OWNER, "url": pages + "/canvas.html"})
    assert opened.status_code == 200
    observed = service.post("/browser/observe", json=OWNER)
    assert observed.status_code == 200, observed.text
    picture = observed.json()
    assert picture["width"] >= 400 and picture["height"] >= 200
    target = {**OWNER, "observation_id": picture["observation_id"], "x": 80, "y": 70}
    evidence = service.post("/browser/pixel-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    # A canvas says nothing but its own label: no words there read as a send, so it is clicked.
    assert evidence.json()["context"]["sends"] is False
    clicked = service.post(
        "/browser/click-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert clicked.status_code == 200, clicked.text
    assert "Lead saved" in clicked.json()["snapshot"]
    assert "jpeg" not in clicked.json()


def test_a_visual_click_on_a_send_button_is_refused_and_its_button_can_be_parked(
    service: TestClient, pages: str
) -> None:
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    service.post("/browser/navigate", json={**OWNER, "url": pages + "/send-form.html"})
    observed = service.post("/browser/observe", json=OWNER)
    assert observed.status_code == 200, observed.text
    # The point is on the words inside the Send button.
    target = {**OWNER, "observation_id": observed.json()["observation_id"], "x": 80, "y": 70}
    evidence = service.post("/browser/pixel-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    assert evidence.json()["context"]["sends"] is True

    refused = service.post(
        "/browser/click-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    parked = service.post("/browser/park", json={**OWNER, "x": 80, "y": 70})

    assert refused.status_code == 403, refused.text
    assert "ProposeElementClick" in refused.json()["error"]
    assert parked.status_code == 200, parked.text
    assert parked.json()["button"] == "Send"


def observation(service: TestClient, pages: str, query: str = "") -> dict[str, object]:
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    assert (
        service.post(
            "/browser/navigate", json={**OWNER, "url": pages + "/canvas.html" + query}
        ).status_code
        == 200
    )
    response = service.post("/browser/observe", json=OWNER)
    assert response.status_code == 200, response.text
    return {**OWNER, "observation_id": response.json()["observation_id"], "x": 80, "y": 70}


@pytest.mark.parametrize(
    "action,body",
    [
        ("press", {"key": "Shift"}),
        ("scroll", {"direction": "down"}),
        ("navigate", {"url": "/canvas.html"}),
    ],
)
def test_input_invalidates_even_an_unchanged_picture(
    service: TestClient, pages: str, action: str, body: dict[str, str]
) -> None:
    target = observation(service, pages)
    if action == "navigate":
        body = {"url": pages + body["url"]}
    assert service.post("/browser/" + action, json={**OWNER, **body}).status_code == 200
    refused = service.post("/browser/pixel-evidence", json=target)
    assert refused.status_code == 409, refused.text
    assert "LocatePageTarget" in refused.json()["error"]


def test_observation_cannot_cross_execution_owners(service: TestClient, pages: str) -> None:
    target = observation(service, pages)
    new_owner = {**OWNER, "epoch": 2}
    assert service.post("/tasks/claim", json=new_owner).status_code == 200
    assert service.post("/browser/pixel-evidence", json=target).status_code == 409
    assert service.post("/browser/pixel-evidence", json={**target, "epoch": 2}).status_code == 409


def test_clicked_observation_cannot_be_reused(service: TestClient, pages: str) -> None:
    target = observation(service, pages)
    evidence = service.post("/browser/pixel-evidence", json=target).json()
    click = {**target, "expected_evidence": evidence["digest"]}
    assert service.post("/browser/click-pixel", json=click).status_code == 200
    assert service.post("/browser/click-pixel", json=click).status_code == 409


@pytest.mark.parametrize(
    "page",
    [
        "empty-credential",
        "credential-surfaces",
        "email-first-login",
        "filled-card",
    ],
)
def test_protected_browser_pages_never_produce_a_pixel_observation(
    service: TestClient, pages: str, page: str
) -> None:
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    service.post("/browser/navigate", json={**OWNER, "url": f"{pages}/{page}.html"})
    refused = service.post("/browser/observe", json=OWNER)
    assert refused.status_code == 409
    assert "jpeg" not in refused.json()


def test_a_page_with_an_ordinary_frame_is_observed_and_clicks_stay_out_of_the_frame(
    service: TestClient, pages: str
) -> None:
    # Most real pages embed a chat or ad frame; Google Flights' was refused as a "framed surface".
    assert service.post("/tasks/claim", json=OWNER).status_code == 200
    service.post("/browser/navigate", json={**OWNER, "url": f"{pages}/framed-public.html"})
    observed = service.post("/browser/observe", json=OWNER)
    assert observed.status_code == 200, observed.text
    inside_the_frame = {
        **OWNER,
        "observation_id": observed.json()["observation_id"],
        "x": 100,
        "y": 250,
    }
    refused = service.post("/browser/pixel-evidence", json=inside_the_frame)
    assert refused.status_code == 400, refused.text
    assert "ReadPageElements" in refused.json()["error"]


def test_click_requires_the_checked_target_digest(service: TestClient, pages: str) -> None:
    target = observation(service, pages)
    assert (
        service.post(
            "/browser/click-pixel", json={**target, "expected_evidence": "wrong"}
        ).status_code
        == 409
    )
    assert "Not saved" in service.post("/browser/snapshot", json=OWNER).json()["snapshot"]


@pytest.mark.parametrize("coordinates", [{"x": -1}, {"x": True}, {"x": "80"}, {"x": 80.5}])
def test_pixel_coordinates_are_strict_viewport_integers(
    service: TestClient, pages: str, coordinates: dict[str, object]
) -> None:
    target = observation(service, pages)
    assert (
        service.post("/browser/pixel-evidence", json={**target, **coordinates}).status_code == 422
    )


def test_click_refuses_offscreen_coordinates(service: TestClient, pages: str) -> None:
    target = observation(service, pages)
    assert service.post("/browser/pixel-evidence", json={**target, "x": 100000}).status_code == 400


def test_a_visual_change_after_scope_check_refuses_the_old_target(
    service: TestClient, pages: str, page_signal: str
) -> None:
    target = observation(service, pages, f"?change={page_signal}")
    evidence = service.post("/browser/pixel-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    apply_page_change(pages, page_signal)
    refused = service.post(
        "/browser/click-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert refused.status_code == 409, refused.text


def test_an_expired_observation_requires_another_capture(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = observation(service, pages)
    later = time.monotonic() + 31
    monkeypatch.setattr(browser_pixels, "time", SimpleNamespace(monotonic=lambda: later))
    assert service.post("/browser/pixel-evidence", json=target).status_code == 409


def test_human_handoff_invalidates_a_browser_observation(service: TestClient, pages: str) -> None:
    target = observation(service, pages)
    assert service.post("/screen/take-over", json={"task_id": OWNER["task_id"]}).status_code == 200
    assert service.post("/browser/pixel-evidence", json=target).status_code == 409
    assert service.post("/screen/hand-back", json={"task_id": OWNER["task_id"]}).status_code == 200
    assert service.post("/browser/pixel-evidence", json=target).status_code == 409
