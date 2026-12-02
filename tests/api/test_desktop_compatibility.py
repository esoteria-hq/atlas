"""Old desktops are refused at the API boundary while recovery remains accessible."""

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketDenialResponse

from atlas import paths


def test_an_old_desktop_cannot_use_the_api_but_can_read_compatibility(client: TestClient) -> None:
    paths.config_file().write_text("desktop:\n  min_version: 0.5.0\n")
    old = {"X-Atlas-Client-Version": "0.4.2"}
    assert client.get("/openapi.json", headers=old).status_code == 426
    response = client.get("/client/compatibility", headers=old)
    assert response.status_code == 200
    assert response.json()["min_version"] == "0.5.0"
    assert client.get("/health", headers=old).status_code == 200
    assert (
        client.get("/openapi.json", headers={"X-Atlas-Client-Version": "0.5.0"}).status_code == 200
    )


def test_the_floor_refuses_old_and_unversioned_sockets(client: TestClient) -> None:
    paths.config_file().write_text("desktop:\n  min_version: 0.5.0\n")
    for protocols in ([], ["atlas-client.0.4.2"], ["atlas-client.bad"]):
        with (
            pytest.raises(WebSocketDenialResponse) as refusal,
            client.websocket_connect("/ws", subprotocols=protocols),
        ):
            pass
        assert refusal.value.status_code == 426
    with client.websocket_connect("/ws", subprotocols=["atlas-client.0.5.0"]):
        pass


def test_the_website_the_gateway_names_needs_no_desktop_version(client: TestClient) -> None:
    """The server serves the website itself, so it is always the server's own version."""
    paths.config_file().write_text("desktop:\n  min_version: 0.5.0\n")
    website = {"X-Atlas-Device": "dev_0123456789abcdef", "X-Atlas-Device-Kind": "website"}

    assert client.get("/openapi.json", headers=website).status_code == 200
    with client.websocket_connect("/ws", headers=website):
        pass


def test_a_shared_page_needs_no_desktop_version(browser: TestClient) -> None:
    paths.config_file().write_text("desktop:\n  min_version: 0.5.0\n")

    assert browser.get("/shared/missing").status_code == 404


@pytest.mark.parametrize(
    ("provider", "method"),
    [("twilio", "POST"), ("whatsapp_business", "POST"), ("whatsapp_business", "GET")],
)
def test_provider_callbacks_are_verified_without_a_desktop_version(
    client: TestClient,
    provider: str,
    method: str,
) -> None:
    paths.config_file().write_text("desktop:\n  min_version: 0.5.0\n")
    response = client.request(method, "/events/" + provider + "/" + "a" * 32)
    assert response.status_code == 404
