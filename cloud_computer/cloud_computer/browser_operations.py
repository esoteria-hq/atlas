"""Bounded browser operations settle after input and observe modal outcomes before attempting a
page read."""

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable, Sequence
from functools import partial
from urllib.parse import urlsplit

from browser_use.browser.events import CloseTabEvent, NavigateToUrlEvent

from cloud_computer.browser_errors import (
    NAVIGATION_FAILED,
    BrowserRefusal,
    NotAllowed,
    PageNotOpened,
    PageStuck,
)
from cloud_computer.browser_forms import Edit
from cloud_computer.browser_session_state import ANSWER_SECONDS as _ANSWER_SECONDS
from cloud_computer.browser_session_state import fresh_tab
from cloud_computer.browser_settle import Operation, Signals, look, operating
from cloud_computer.browser_startup import ReadySession
from cloud_computer.contracts import Page
from cloud_computer.credentials import refuse_filled_credentials, within
from cloud_computer.files import FileRefusal
from cloud_computer.page_calls import evaluate


async def perform(
    session: ReadySession,
    action: Callable[[ReadySession], Awaitable[None]] | None,
    edits: Sequence[Edit],
    seconds: float,
    prepare: Callable[[ReadySession], Awaitable[None]],
    answering: Callable[[ReadySession], Awaitable[str | None]],
    read: Callable[[ReadySession, Edit | None], Awaitable[Page]],
    signals: Signals | None = None,
    *,
    opens_a_page: bool = False,
) -> Page:
    """Run once inside the original budget, wait for the page to settle, then return protected
    page or modal evidence with what the action changed (`browser_settle`).

    An action on the page in front first refuses filled private fields there. Moving to another
    page (`opens_a_page`: opening a web address, going back or forward in history, or switching
    tabs) does not act on the page being left, so only the page it lands on is checked;
    refreshing and `javascript:` addresses act on the page in front and are checked first.

    Uncertain effects propagate for observation, never automatic replay.
    """
    pending = session.dialogs.observation()
    if pending is not None:
        if action is not None:
            raise NotAllowed("Resolve the pending website dialog before further input.")
        return pending
    operation: Operation | None = None
    try:
        async with within(seconds):
            deadline = time.monotonic() + seconds
            await prepare(session)
            notice = await answering(session)
            if action is not None:
                current = await session.must_get_current_page()
                if not opens_a_page:
                    await refuse_filled_credentials(
                        current, give_up_after=seconds, admit_own_fills=True
                    )
                proof = Page(
                    url=await current.get_url(), title=await current.get_title(), snapshot=""
                )
                operation = Operation(session, signals or Signals(), deadline)
                operation.before = await look(session)
                pending = await session.dialogs.run(
                    partial(_act_and_settle, operation, action), proof, deadline
                )
                if pending is not None:
                    return pending
            page = session.dialogs.feedback(await read(session, edits[0] if edits else None))
            if operation is not None:
                page = page.model_copy(update={"change": operation.change()})
    except TimeoutError:
        raise PageStuck(
            f"The page didn't settle within {seconds:.0f} seconds. "
            "Inspect its current outcome before trying another action."
        ) from None
    except (BrowserRefusal, FileRefusal):
        raise
    except asyncio.CancelledError:
        task = asyncio.current_task()
        if task is not None and task.cancelling():
            raise
        raise PageStuck("Chrome interrupted the operation. Read the page again.") from None
    except Exception as error:
        raise BrowserRefusal(f"The browser couldn't do that: {error}") from error
    return page.model_copy(update={"notice": notice}) if notice else page


async def open_url(
    session: ReadySession,
    url: str,
    *,
    new_tab: bool,
    seconds: float,
    dispatch: Callable[[ReadySession, object], Awaitable[object]],
    explain: Callable[[str, str], str] | None = None,
) -> None:
    event = NavigateToUrlEvent(
        url=url,
        new_tab=new_tab,
        wait_until="domcontentloaded",
        event_timeout=seconds,
    )
    try:
        await dispatch(session, event)
    except RuntimeError as error:
        if not str(error).startswith(NAVIGATION_FAILED):
            raise
        reason = str(error).removeprefix(NAVIGATION_FAILED)
        reason = explain(url, reason) if explain else reason
        raise PageNotOpened(f"Couldn't open {url}: {reason}") from None


def is_web_address(url: str) -> bool:
    return urlsplit(url).scheme in {"http", "https"}


async def _act_and_settle(
    operation: Operation, action: Callable[[ReadySession], Awaitable[None]]
) -> None:
    with operating(operation):
        await action(operation.session)
        await operation.settle()


async def answering_tab(
    session: ReadySession,
    last_url: str,
    seconds: float,
    dispatch: Callable[[ReadySession, object], Awaitable[object]],
) -> str | None:
    """Keep an answering tab; otherwise create a blank replacement, confirm the old tab
    closed, then reopen the last page Atlas read and report the recovery."""
    page = await session.get_current_page()
    if page is None:
        return None
    try:
        async with asyncio.timeout(_ANSWER_SECONDS):
            await evaluate(page, "() => 1")
        return None
    except Exception:  # noqa: BLE001 - a crashed tab fails in many ways; all mean "reopen"
        pass
    stuck = session.agent_focus_target_id
    reopened = last_url or "about:blank"
    await fresh_tab(session, dispatch)
    if stuck is not None:
        # A crashed tab may already be gone, so closing it can fail; the wait below confirms.
        with contextlib.suppress(Exception):
            await dispatch(session, CloseTabEvent(target_id=stuck))
        await session.wait_until_closed(stuck, deadline=time.monotonic() + seconds)
    await dispatch(session, NavigateToUrlEvent(url=reopened, event_timeout=seconds))
    return f"The tab stopped answering, so Atlas opened {reopened} again in a new one."
