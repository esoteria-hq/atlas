"""Condition waits observe real page progress and preserve explicit finite timeouts."""

import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from tests.conftest import ASKER, apply_page_change
from tests.test_working_a_page import open_page, ref_of


def test_waiting_for_visible_results_returns_a_fresh_observation(
    service: TestClient, pages: str, page_signal: str
) -> None:
    open_page(service, f"{pages}/condition-wait.html?change={page_signal}")
    with ThreadPoolExecutor() as pool:

        def change_site() -> None:
            time.sleep(0.3)
            apply_page_change(pages, page_signal)

        changing = pool.submit(change_site)
        result = service.post(
            "/browser/wait", json={**ASKER, "text": "Found 17 leads", "timeout": 1.5}
        )
        changing.result(timeout=10)
    assert result.status_code == 200, result.text
    assert result.json()["wait"]["matched"] is True
    assert "Found 17 leads" in result.json()["snapshot"]


@pytest.mark.parametrize(("query", "loading"), [("empty", False), ("empty&busy", True)])
def test_timeout_distinguishes_empty_settled_and_busy_pages(
    service: TestClient, pages: str, query: str, loading: bool
) -> None:
    open_page(service, f"{pages}/condition-wait.html?{query}")
    result = service.post("/browser/wait", json={**ASKER, "text": "Missing", "timeout": 0.1})
    assert result.status_code == 200, result.text
    assert result.json()["wait"]["matched"] is False
    assert result.json()["wait"]["timed_out"] is True
    assert result.json()["wait"]["loading"] is loading
    assert "frames omitted" in result.json()["wait"]["detail"]


def test_waits_for_the_observed_control_to_be_disabled(
    service: TestClient, pages: str, page_signal: str
) -> None:
    page = open_page(service, f"{pages}/condition-wait.html?change={page_signal}")
    with ThreadPoolExecutor() as pool:

        def change_site() -> None:
            time.sleep(0.3)
            apply_page_change(pages, page_signal)

        changing = pool.submit(change_site)
        result = service.post(
            "/browser/wait",
            json={
                **ASKER,
                "ref": ref_of(page, "button", "Processing"),
                "state": "disabled",
                "timeout": 1.5,
            },
        )
        changing.result(timeout=10)
    assert result.status_code == 200, result.text
    assert result.json()["wait"]["matched"] is True
    assert "Found 17 leads" in result.json()["snapshot"]


def test_unchecked_wait_refuses_an_ordinary_text_field(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/form.html")
    result = service.post(
        "/browser/wait",
        json={
            **ASKER,
            "ref": ref_of(page, "textbox", "Name"),
            "state": "unchecked",
            "timeout": 0.1,
        },
    )
    assert result.status_code == 400, result.text
    assert "checked state" in result.json()["error"]


def test_document_replacement_between_condition_check_and_read_interrupts_the_wait(
    service: TestClient, pages: str, page_signal: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from typing import Any

    import httpx
    from cdp_use import CDPClient

    open_page(service, f"{pages}/condition-wait.html?replace&change={page_signal}")
    send = CDPClient.send_raw
    changed = False

    async def delayed(
        client: CDPClient, method: str, params: Any = None, session_id: str | None = None
    ) -> dict[str, Any]:
        nonlocal changed
        if method == "Runtime.evaluate" and "The next page" in str(params) and not changed:
            changed = True
            await asyncio.to_thread(apply_page_change, pages, page_signal)
            async with httpx.AsyncClient() as site:
                deadline = time.monotonic() + 2
                while (await site.get(f"{pages}/page-signals/{page_signal}new")).text != "visited":
                    assert time.monotonic() < deadline
                    await asyncio.sleep(0.02)
            await asyncio.sleep(0.15)
        return await send(client, method, params, session_id)

    monkeypatch.setattr(CDPClient, "send_raw", delayed)
    result = service.post("/browser/wait", json={**ASKER, "text": "The next page", "timeout": 1.5})
    assert changed
    assert result.status_code == 409, result.text
    assert "page changed" in result.json()["error"]
