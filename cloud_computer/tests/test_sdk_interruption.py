"""An SDK-owned cancelled observation is an HTTP refusal, not a dropped request."""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from cdp_use import CDPClient

from tests.conftest import ASKER, service_on


@pytest.mark.parametrize("cancel_request", [False, True])
@pytest.mark.parametrize(
    ("route", "body"),
    [
        ("snapshot", {}),
        ("read", {}),
        ("search", {"pattern": "seat"}),
        ("find", {"selector": "p"}),
        ("picture", {}),
    ],
)
def test_sdk_interruption_does_not_mask_request_cancellation(
    data_dir: Path,
    pages: str,
    monkeypatch: pytest.MonkeyPatch,
    cancel_request: bool,
    route: str,
    body: dict[str, str],
) -> None:
    send = CDPClient.send_raw
    interrupt = True

    async def chrome(
        client: CDPClient,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        nonlocal interrupt
        if (
            method == "Runtime.evaluate"
            and params
            and params.get("expression") == "(() => 1)()"
            and interrupt
        ):
            interrupt = False
            if cancel_request:
                task = asyncio.current_task()
                assert task is not None
                task.cancel()
                await asyncio.sleep(0)
            raise asyncio.CancelledError("synthetic-private-cancellation-value")
        return await send(client, method, params, session_id)

    with service_on(data_dir, give_up_after=3) as service:
        assert (
            service.post(
                "/browser/navigate", json={**ASKER, "url": pages + "/pricing.html"}
            ).status_code
            == 200
        )
        monkeypatch.setattr(CDPClient, "send_raw", chrome)
        if cancel_request:
            with pytest.raises(RuntimeError, match="No response returned"):
                service.post(f"/browser/{route}", json={**ASKER, **body})
        else:
            result = service.post(f"/browser/{route}", json={**ASKER, **body})
            assert result.status_code == 504, result.text
            assert "interrupted" in result.json()["error"]
            assert "synthetic-private" not in result.text
            assert "snapshot" not in result.json()
        assert not interrupt
        assert service.get("/activity").status_code == 200
        recovered = service.post("/browser/snapshot", json=ASKER)
        assert recovered.status_code == 200, recovered.text
        assert "$40 per seat each month" in recovered.json()["snapshot"]
