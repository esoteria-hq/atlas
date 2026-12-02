"""The cloud HTTP operation budget also bounds recovery of its old unresponsive tab."""

import asyncio
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from cdp_use import CDPClient

from tests.conftest import ASKER, service_on


def test_old_tab_recovery_cannot_escape_the_observation_deadline(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    send = CDPClient.send_raw
    lose_context = False
    repairing = False
    repaired = threading.Event()
    cancelled = False
    navigation_sent = False

    async def chrome(
        client: CDPClient,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        nonlocal lose_context, repairing, cancelled, navigation_sent
        if (
            method == "Runtime.evaluate"
            and params
            and params.get("expression") == "(() => 1)()"
            and lose_context
        ):
            lose_context = False
            raise RuntimeError("Execution context was destroyed")
        if (
            method == "Page.navigate"
            and params
            and params.get("url") == pages + "/pricing.html"
            and repairing
        ):
            repairing = False
            try:
                await asyncio.sleep(5)
                navigation_sent = True
                return await send(client, method, params, session_id)
            except asyncio.CancelledError:
                cancelled = True
                raise
            finally:
                repaired.set()
        return await send(client, method, params, session_id)

    with service_on(data_dir, give_up_after=3) as service:
        opened = service.post("/browser/navigate", json={**ASKER, "url": pages + "/pricing.html"})
        assert opened.status_code == 200, opened.text
        monkeypatch.setattr(CDPClient, "send_raw", chrome)
        lose_context = repairing = True
        started = time.monotonic()
        result = service.post("/browser/snapshot", json=ASKER)
        elapsed = time.monotonic() - started
        assert not lose_context and not repairing, "The external old-tab recovery must be reached."
        assert result.status_code == 504, result.text
        assert elapsed < 4.5, (
            f"Old-tab recovery escaped the three-second operation budget: {elapsed}"
        )
        assert service.get("/activity").status_code == 200
        assert cancelled and repaired.is_set(), (
            "Timed-out Chrome handlers must drain before HTTP returns."
        )
        assert service.post("/screen/take-over").status_code == 200
        assert not navigation_sent, (
            "Timed-out navigation must not dispatch after private Take over."
        )
        assert service.post("/browser/snapshot", json=ASKER).status_code == 409
        assert service.post("/screen/hand-back").status_code == 200
        recovered = service.post(
            "/browser/navigate", json={**ASKER, "url": pages + "/pricing.html"}
        )
        assert recovered.status_code == 200, recovered.text
        assert "$40 per seat each month" in recovered.json()["snapshot"]
        tabs = service.post("/browser/tabs", json={**ASKER, "action": "list"})
        assert tabs.status_code == 200
        assert len(tabs.json()["tabs"]) == 1


def test_repair_does_not_reload_a_copy_when_chrome_cannot_close_the_old_tab(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    send = CDPClient.send_raw
    lose_context = True
    reloaded = False

    async def chrome(
        client: CDPClient,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        nonlocal lose_context, reloaded
        if (
            method == "Runtime.evaluate"
            and params
            and params.get("expression") == "(() => 1)()"
            and lose_context
        ):
            lose_context = False
            raise RuntimeError("Execution context was destroyed")
        if method == "Target.closeTarget":
            raise RuntimeError("Chrome could not close that target")
        if method == "Page.navigate" and params and params.get("url") == pages + "/pricing.html":
            reloaded = True
        return await send(client, method, params, session_id)

    with service_on(data_dir, give_up_after=3) as service:
        opened = service.post("/browser/navigate", json={**ASKER, "url": pages + "/pricing.html"})
        assert opened.status_code == 200, opened.text
        monkeypatch.setattr(CDPClient, "send_raw", chrome)
        result = service.post("/browser/snapshot", json=ASKER)
        assert not lose_context
        assert result.status_code == 504, result.text
        assert not reloaded, (
            "A failed close must not create another rendering copy of the old page."
        )
        assert service.get("/activity").status_code == 200
