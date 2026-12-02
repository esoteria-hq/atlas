"""Hand back recovers an interrupted browser attachment without reopening the page."""

import asyncio
from typing import Any

import pytest
from browser_use import BrowserSession
from cdp_use import CDPClient
from fastapi.testclient import TestClient


@pytest.mark.parametrize(
    ("connection_returns", "page_state"),
    [(True, "present"), (False, "present"), (True, "other"), (True, "none")],
)
def test_hand_back_reconnects_without_reopening_the_page(
    service: TestClient,
    pages: str,
    monkeypatch: pytest.MonkeyPatch,
    connection_returns: bool,
    page_state: str,
) -> None:
    sessions: list[BrowserSession] = []
    start, send = BrowserSession.start, CDPClient.send_raw
    interrupted = False
    watch_creations = False
    created: list[str] = []

    async def started(session: BrowserSession) -> None:
        await start(session)
        sessions.append(session)

    async def transport(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        if watch_creations and method == "Target.createTarget":
            created.append(method)
        if interrupted and method == "Target.setAutoAttach" and session_id is None:
            raise ConnectionError("Controlled attachment interruption")
        return await send(client, method, params, session_id)

    monkeypatch.setattr(BrowserSession, "start", started)
    monkeypatch.setattr(CDPClient, "send_raw", transport)
    task = "private-reconnect"
    owner = {"session_id": task, "task_id": task, "trigger": "chat"}
    opened = service.post("/browser/navigate", json={**owner, "url": pages + "/site-session.html"})
    assert opened.status_code == 200, opened.text
    tabs_before = service.post("/browser/tabs", json=owner).json()
    assert service.post("/screen/take-over", json={"task_id": task}).status_code == 200
    assert len(sessions) == 1
    # Exercise one explicit failed attachment, without a second SDK reconnect racing it.
    sessions[0]._intentional_stop = True  # pyright: ignore[reportPrivateUsage] - the test stops the session as browser_use's own stop marks it
    previous = sessions[0].agent_focus_target_id
    assert previous is not None
    interrupted = True
    try:
        assert service.portal is not None
        with pytest.raises(ConnectionError):
            service.portal.call(sessions[0].reconnect)
    finally:
        interrupted = not connection_returns
    if page_state != "present":
        assert service.portal is not None and sessions[0].cdp_url is not None
        replacement = pages + "/pricing.html" if page_state == "other" else None
        before = service.portal.call(_change_pages, sessions[0].cdp_url, previous, replacement)
        assert previous not in before
        watch_creations = True
        refused = service.post("/screen/hand-back", json={"task_id": task})
        assert refused.status_code == 504, refused.text
        assert service.get("/screen/control", params={"task_id": task}).json()["holder"] == "rep"
        assert not created
        assert service.portal.call(_change_pages, sessions[0].cdp_url, None, None) == before
        return
    if not connection_returns:
        refused = service.post("/screen/hand-back", json={"task_id": task})
        assert refused.status_code == 504, refused.text
        assert "You still have control" in refused.text
        assert service.get("/screen/control", params={"task_id": task}).json()["holder"] == "rep"
        interrupted = False
    assert service.get("/screen/control", params={"task_id": task}).json()["holder"] == "rep"
    handed_back = service.post("/screen/hand-back", json={"task_id": task})
    assert handed_back.status_code == 200, handed_back.text
    assert handed_back.json()["holder"] == "atlas"
    result = service.post("/browser/snapshot", json=owner)
    assert result.status_code == 200, result.text
    assert result.json()["url"] == pages + "/site-session.html"
    assert service.post("/browser/tabs", json=owner).json() == tabs_before


async def _change_pages(url: str, close: str | None, replacement: str | None) -> list[str]:
    client = CDPClient(url)
    await client.start()
    try:
        if replacement:
            await client.send.Target.createTarget(params={"url": replacement})
        if close:
            await client.send.Target.closeTarget(params={"targetId": close})
        async with asyncio.timeout(5):
            while True:
                targets = (await client.send.Target.getTargets())["targetInfos"]
                pages = sorted(target["targetId"] for target in targets if target["type"] == "page")
                if close is None or close not in pages:
                    return pages
                await asyncio.sleep(0.01)
    finally:
        await client.stop()
