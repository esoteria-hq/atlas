"""Chrome's known navigation refusal survives optional driver focus housekeeping."""

import asyncio
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from cdp_use import CDPClient
from fastapi.testclient import TestClient

from cloud_computer.browser_proxy import BrowserProxy
from tests.conftest import ASKER, service_on


@pytest.fixture
def service(data_dir: Path) -> Iterator[TestClient]:
    """Chrome's own refusal: the cloud computer's proxy as it runs there, which Chrome sends no
    loopback address through."""
    with service_on(data_dir, proxy=BrowserProxy()) as client:
        yield client


def test_known_navigation_refusal_is_not_hidden_by_debugger_resume(
    service: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    send = CDPClient.send_raw
    refused = False
    held = 0

    async def delayed(
        client: CDPClient,
        method: str,
        params: Any = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        nonlocal refused, held
        if refused and method == "Runtime.runIfWaitingForDebugger":
            held += 1
            # The network result is already known. A renderer's optional resume answer must
            # not replace that error with the service fixture's normal three-second timeout.
            await asyncio.sleep(4)
        result = await send(client, method, params, session_id)
        if method == "Page.navigate" and result.get("errorText") == "net::ERR_CONNECTION_REFUSED":
            refused = True
        return result

    monkeypatch.setattr(CDPClient, "send_raw", delayed)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        unused = probe.getsockname()[1]
    url = f"http://127.0.0.1:{unused}/"

    response = service.post("/browser/navigate", json={**ASKER, "url": url})

    assert refused
    assert response.status_code == 502, response.json()
    assert response.json() == {"error": f"Couldn't open {url}: net::ERR_CONNECTION_REFUSED"}
    # The fixed driver omits this unconditional no-op rather than waiting longer or retrying.
    assert held == 0
