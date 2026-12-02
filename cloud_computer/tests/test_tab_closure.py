"""Closing a tab confirms its disappearance, even when Chrome acknowledges before destroying it."""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from cdp_use import CDPClient

from cloud_computer.browser import Browser
from cloud_computer.browser_errors import PageStuck
from tests.test_working_a_page import ref_of


@pytest.mark.parametrize("finishes", [True, False])
def test_tab_close_waits_for_chrome_and_never_repeats_the_close(
    tmp_path: Path, pages: str, monkeypatch: pytest.MonkeyPatch, finishes: bool
) -> None:
    send = CDPClient.send_raw
    attempted: list[str] = []
    pending: list[asyncio.Task[dict[str, Any]]] = []
    active = False

    async def delayed(client: CDPClient, params: Any, session_id: str | None) -> dict[str, Any]:
        await asyncio.sleep(0.25)
        return await send(client, "Target.closeTarget", params, session_id)

    async def acknowledged(
        client: CDPClient,
        method: str,
        params: Any = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        if active and method == "Target.closeTarget":
            attempted.append(str(params["targetId"]))
            if finishes:
                pending.append(asyncio.create_task(delayed(client, params, session_id)))
            return {"success": True}
        return await send(client, method, params, session_id)

    monkeypatch.setattr(CDPClient, "send_raw", acknowledged)

    async def exercise() -> None:
        nonlocal active
        browser = Browser(tmp_path, headless=True, give_up_after=10)
        try:
            await browser.start()
            page = await browser.navigate(pages + "/form.html")
            await browser.click(ref_of(page.model_dump(), "link", "Open pricing in a new tab"))
            pricing = next(tab for tab in await browser.tabs() if tab.title == "Acme pricing")
            active = True

            if finishes:
                remaining = await browser.close_tab(pricing.tab)
                assert "Acme pricing" not in {tab.title for tab in remaining}
                assert any(tab.title == "Lead form" for tab in remaining)
            else:
                with pytest.raises(PageStuck, match="did not confirm.*closed"):
                    await browser.close_tab(pricing.tab)
                assert "Acme pricing" in {tab.title for tab in await browser.tabs()}
            assert len(attempted) == 1
        finally:
            active = False
            await asyncio.gather(*pending)
            await browser.close()

    asyncio.run(exercise())
