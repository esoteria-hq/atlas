"""A picture of the page in front, for Atlas to look at when its text doesn't make sense."""

import base64

from fastapi.testclient import TestClient

from tests.conftest import ASKER


def test_a_picture_of_the_page_in_front_is_a_jpeg_with_its_address_and_title(
    service: TestClient, pages: str
) -> None:
    service.post("/browser/navigate", json={"url": f"{pages}/pricing.html", **ASKER})

    response = service.post("/browser/picture", json=ASKER)

    assert response.status_code == 200
    picture = response.json()
    assert picture["url"] == f"{pages}/pricing.html"
    assert picture["title"] == "Acme pricing"
    jpeg = base64.b64decode(picture["jpeg"])
    assert jpeg[:3] == b"\xff\xd8\xff"
    assert len(jpeg) > 5_000
