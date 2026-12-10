"""Non-focus iframe attachment and credential frame checks stay within tight time bounds."""

from __future__ import annotations

import asyncio
import time
from typing import Any, cast

import pytest
from browser_use import BrowserProfile
from browser_use.actor.page import Page as TargetPage

from cloud_computer import browser_startup, credentials
from cloud_computer.browser_errors import PageStuck, RepTookOver
from cloud_computer.browser_startup import ReadySession


class _NeverValidatingSessionManager:
    async def validate_session(self, target_id: str) -> bool:
        del target_id
        return False


class _TargetInfoNamespace:
    async def getTargetInfo(self, params: dict[str, Any]) -> dict[str, Any]:
        target_id = str(params["targetId"])
        kind = "iframe" if "iframe" in target_id else "page"
        return {"targetInfo": {"targetId": target_id, "type": kind}}


class _FakeSend:
    Target = _TargetInfoNamespace()


class _FakeRootClient:
    send = _FakeSend()


def _session_with_unvalidated_targets() -> ReadySession:
    session = ReadySession(
        cdp_url="http://127.0.0.1:1", browser_profile=BrowserProfile(headless=True)
    )
    session.agent_focus_target_id = "main-page-target"
    session.session_manager = cast(Any, _NeverValidatingSessionManager())
    session._cdp_client_root = cast(Any, _FakeRootClient())  # pyright: ignore[reportPrivateUsage] - test injects a stand-in CDP client without starting Chrome
    return session


class _HangingPage:
    _target_id = "main-page-target"
    _client: Any = None

    @property
    async def session_id(self) -> str:
        await asyncio.sleep(5.0)
        return "session-1"


def test_non_focus_iframe_attach_caps_at_short_timeout_and_raises_value_error() -> None:
    session = _session_with_unvalidated_targets()

    async def exercise() -> float:
        started = time.monotonic()
        async with asyncio.timeout(3.0):
            with pytest.raises(ValueError, match="iframe-target"):
                await session.get_or_create_cdp_session("iframe-target", focus=False)
        return time.monotonic() - started

    elapsed = asyncio.run(exercise())
    assert elapsed <= 2.5, (
        f"Non-focus iframe lookup waited {elapsed:.2f}s instead of capping at ~2s."
    )


def test_focused_and_main_targets_keep_attach_seconds_and_raise_page_stuck(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(browser_startup, "_ATTACH_SECONDS", 0.15)
    session = _session_with_unvalidated_targets()

    async def exercise() -> None:
        with pytest.raises(PageStuck):
            await session.get_or_create_cdp_session("new-page-target", focus=True)
        with pytest.raises(PageStuck):
            await session.get_or_create_cdp_session("new-page-target", focus=False)
        with pytest.raises(PageStuck):
            await session.get_or_create_cdp_session("main-page-target", focus=False)

    asyncio.run(exercise())


def test_refuse_filled_credentials_bounds_check_to_outer_deadline() -> None:
    page = cast(TargetPage, _HangingPage())

    async def exercise_direct_deadline() -> float:
        loop = asyncio.get_running_loop()
        token = credentials._DEADLINE.set(loop.time() + 0.2)  # pyright: ignore[reportPrivateUsage] - test sets the action deadline ContextVar directly
        started = time.monotonic()
        try:
            async with asyncio.timeout(1.0):
                with pytest.raises(RepTookOver, match="did not finish in time"):
                    await credentials.refuse_filled_credentials(page, give_up_after=25.0)
        finally:
            credentials._DEADLINE.reset(token)  # pyright: ignore[reportPrivateUsage] - test resets the action deadline ContextVar it set
        return time.monotonic() - started

    elapsed = asyncio.run(exercise_direct_deadline())
    assert elapsed <= 0.6, f"Privacy check waited {elapsed:.2f}s past the 0.2s outer deadline."

    async def exercise_within_deadline() -> float:
        started = time.monotonic()
        async with credentials.within(0.2):
            with pytest.raises(RepTookOver, match="did not finish in time"):
                await credentials.refuse_filled_credentials(page, give_up_after=25.0)
        return time.monotonic() - started

    elapsed_within = asyncio.run(exercise_within_deadline())
    assert elapsed_within <= 0.6, (
        f"Privacy check inside within() waited {elapsed_within:.2f}s past the 0.2s budget."
    )
