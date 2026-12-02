"""Image crops keep the original verified viewport identity and coordinates."""

import base64
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from tests.test_browser_pixels import OWNER, observation


def test_crop_retains_viewport_coordinates_and_does_not_consume_the_click(
    service: TestClient, pages: str
) -> None:
    target = observation(service, pages)
    bounds = {"x": 40, "y": 40, "width": 120, "height": 60}
    cropped = service.post(
        "/browser/crop", json={**OWNER, "observation_id": target["observation_id"], "crop": bounds}
    )
    assert cropped.status_code == 200, cropped.text
    result = cropped.json()
    assert result["observation_id"] == target["observation_id"]
    assert result["crop"] == bounds
    assert result["width"] >= 400 and result["height"] >= 200
    with Image.open(io.BytesIO(base64.b64decode(result["jpeg"]))) as image:
        assert image.size == (120, 60)
        pixel = image.convert("RGB").getpixel((4, 4))
        assert isinstance(pixel, tuple) and len(pixel) == 3
        r, g, b = pixel
        assert abs(r - 17) < 35 and abs(g - 34) < 35 and abs(b - 102) < 35
    evidence = service.post("/browser/pixel-evidence", json=target)
    assert evidence.status_code == 200, evidence.text
    clicked = service.post(
        "/browser/click-pixel", json={**target, "expected_evidence": evidence.json()["digest"]}
    )
    assert clicked.status_code == 200, clicked.text
    assert "Lead saved" in clicked.json()["snapshot"]


@pytest.mark.parametrize(
    "bounds,status",
    [
        ({"x": -1, "y": 0, "width": 100, "height": 100}, 422),
        ({"x": 0, "y": 0, "width": 0, "height": 100}, 422),
        ({"x": 9999, "y": 0, "width": 100, "height": 100}, 400),
    ],
)
def test_crop_refuses_invalid_or_offscreen_bounds(
    service: TestClient, pages: str, bounds: dict[str, int], status: int
) -> None:
    target = observation(service, pages)
    result = service.post(
        "/browser/crop", json={**OWNER, "observation_id": target["observation_id"], "crop": bounds}
    )
    assert result.status_code == status, result.text
    assert "jpeg" not in result.json()


def test_crop_refuses_an_observation_invalidated_by_browser_input(
    service: TestClient, pages: str
) -> None:
    target = observation(service, pages)
    assert service.post("/browser/press", json={**OWNER, "key": "Shift"}).status_code == 200
    result = service.post(
        "/browser/crop",
        json={
            **OWNER,
            "observation_id": target["observation_id"],
            "crop": {"x": 40, "y": 40, "width": 120, "height": 60},
        },
    )
    assert result.status_code == 409, result.text
    assert "jpeg" not in result.json()
