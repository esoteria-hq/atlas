"""Live browser target/form evidence and its post-observation credential check."""

import hashlib
import json
from collections.abc import Awaitable, Callable

from browser_use.actor.page import Page as TargetPage

from cloud_computer.action_evidence import SCRIPT
from cloud_computer.browser_startup import ReadySession
from cloud_computer.credentials import refuse_filled_credentials
from cloud_computer.page_calls import call_on, evaluate
from cloud_computer.parking import PRESSES, pressed_key, pressed_send, typed_key


async def inspect_target(
    session: ReadySession,
    resolve: Callable[[ReadySession, int], Awaitable[int]],
    ref: int | None,
    *,
    target: int | None,
    seconds: float,
    key: str | None = None,
    text: str | None = None,
) -> dict[str, object]:
    """Observe the current control and optional destination, then check credentials before
    releasing values: the only check evidence has. Callers compare the digest again at dispatch.
    """
    page = await session.must_get_current_page()
    if ref is None:
        raw = await evaluate(page, "() => (" + SCRIPT + ").call(document.activeElement)")
        presses = await focused_presses(page, pressed_key(key)) if key else "[]"
    else:
        backend = await resolve(session, ref)
        raw = await call_on(session, backend, SCRIPT)
        presses = await call_on(
            session, backend, PRESSES, typed_key(text) if text is not None else ""
        )
    if target is not None:
        dropped = await call_on(session, await resolve(session, target), SCRIPT)
        raw = json.dumps({"source": json.loads(raw), "target": json.loads(dropped)})
    else:
        raw = json.dumps({**json.loads(raw), "sends": pressed_send(presses) is not None})
    await refuse_filled_credentials(page, give_up_after=seconds, admit_own_fills=True)
    return {"digest": hashlib.sha256(raw.encode()).hexdigest(), "context": json.loads(raw)}


async def focused_presses(page: TargetPage, key: str) -> str:
    """Read which controls a key presses on the current focused field, without sending input."""
    return await evaluate(page, "(key) => (" + PRESSES + ").call(document.activeElement, key)", key)
