"""Guarded hover/click variants, element-centred drag input, scrolling and held-button cleanup."""

import asyncio
import contextlib
import json
import random
from collections.abc import Awaitable, Callable, Sequence
from typing import Literal, cast

from browser_use.actor.page import Page as TargetPage
from browser_use.browser.events import ScrollEvent, ScrollToTextEvent
from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
)
from cdp_use import CDPClient

from cloud_computer.browser_errors import NotAllowed, RepTookOver
from cloud_computer.browser_startup import ReadySession
from cloud_computer.credentials import SENSITIVE_ELEMENT, refuse_filled_credentials
from cloud_computer.human_input import resting_on
from cloud_computer.page_calls import call_on, evaluate
from cloud_computer.page_scripts import method
from cloud_computer.pointer_events import MOST_REAIMS, Pointer, click_sequence

# Coordinates belong only to an uncovered endpoint in the main page and every shadow root.
CENTRE = """function(scroll) {
 if (window !== window.top) return '';
 if (!this.checkVisibility({opacityProperty:true, visibilityProperty:true})) return '';
 if (scroll) this.scrollIntoView({block: 'center', inline: 'center'});
 const box = this.getBoundingClientRect();
 const x = box.left + box.width / 2, y = box.top + box.height / 2;
 if (!box.width || !box.height || x < 0 || y < 0 || x > innerWidth || y > innerHeight) return '';
 let endpoint = this;
 while (endpoint) {
   const root = endpoint.getRootNode();
   if (root.mode === 'closed') return '';
   if (typeof root.elementFromPoint !== 'function') return '';
   const hit = root.elementFromPoint(x, y);
   if (!hit || !endpoint.contains(hit)) return '';
   endpoint = root.host;
 }
 return JSON.stringify([x, y]);
}"""


async def drag_onto(
    session: ReadySession, source: EnhancedDOMTreeNode, onto: EnhancedDOMTreeNode
) -> None:
    """Drag `source` onto `onto`, as a hand would (`drag`), from centre to centre; NotAllowed
    unless both are on screen in the page itself, uncovered."""
    start = await call_on(session, source.backend_node_id, CENTRE, "scroll")
    end = await call_on(session, onto.backend_node_id, CENTRE, "")
    if not start or not end:
        raise NotAllowed(
            "Dragging works between elements of the page itself, both on screen: "
            "scroll so both show, or ask the user to Take over for a framed one."
        )
    page = await session.must_get_current_page()

    async def unmoved() -> None:
        if await call_on(session, source.backend_node_id, CENTRE, "") != start:
            raise NotAllowed("The drag's start moved or became covered; observe it again.")
        if await call_on(session, onto.backend_node_id, CENTRE, "") != end:
            raise NotAllowed("The drag's drop target moved or became covered; observe it again.")

    await drag(page, json.loads(start), json.loads(end), unmoved)


async def scroll(
    session: ReadySession,
    dispatched: Callable[[ReadySession, object], Awaitable[object]],
    direction: Literal["up", "down", "left", "right"],
    pages: float,
    node: EnhancedDOMTreeNode | None,
    to_text: str | None,
) -> None:
    """Scroll `pages` screens `direction` (in `node`, or the page), or bring `to_text` into view
    (browser-use's find_text); NotAllowed when those words aren't on the page."""
    if to_text:
        try:
            await dispatched(session, ScrollToTextEvent(text=to_text))
        except Exception as error:  # browser-use raises when it isn't there
            raise NotAllowed(
                f"'{to_text}' isn't on the page, or not where it can be seen."
            ) from error
        return
    page = await session.must_get_current_page()
    sideways = direction in ("left", "right")
    screen = int(
        await evaluate(page, f"() => window.{'innerWidth' if sideways else 'innerHeight'}") or 800
    )
    await dispatched(
        session, ScrollEvent(direction=direction, amount=int(screen * pages), node=node)
    )


async def drag(
    page: TargetPage,
    start: list[float],
    end: list[float],
    arrived: Callable[[], Awaitable[None]],
) -> None:
    """Glide to `start`, run `arrived` (which raises to stop before any press), press, move to
    `end` holding the left button and release. Chrome starts an HTML5 drag only when each move
    names the held button as well as the mask, which browser-use's Mouse.move doesn't."""
    pointer = Pointer(page._client, await page.session_id, start[0], start[1])  # pyright: ignore[reportPrivateUsage] - browser_use's page keeps its CDP client private
    await pointer.glide(*start)
    await arrived()
    async with pointer.held("left"):
        for step in range(1, 11):
            await pointer.move(
                start[0] + (end[0] - start[0]) * step / 10,
                start[1] + (end[1] - start[1]) * step / 10,
            )


# What came of gliding onto a target: "reached" (it is under the pointer, uncovered),
# "lost" (the glide left it covered, off screen or somewhere else) or "unreachable" (no glide:
# its centre was covered, framed or off screen before it).
Reach = Literal["reached", "lost", "unreachable"]
COVERED = "The pointer target moved or became covered; observe it again."
_COVERING_OVERLAY = method("coveringOverlay", "overlay.js")
# Sites open a hover menu 100-300 ms after the pointer arrives; resting this long shows it.
REST_BEFORE_PRESS = (0.2, 0.3)


def _parse_overlay_info(raw: str) -> dict[str, object] | None:
    if not raw:
        return None
    try:
        info = json.loads(raw)
    except ValueError:
        return None
    return cast(dict[str, object], info) if isinstance(info, dict) else None


def _format_overlay_reason(raw: str, fallback: str) -> str:
    data = _parse_overlay_info(raw)
    if data is None:
        return fallback
    kind = str(data.get("kind") or "")
    role = str(data.get("role") or "").strip()
    label = str(data.get("label") or "").strip()
    raw_controls = data.get("controls")
    controls = (
        [str(item).strip() for item in cast(list[object], raw_controls) if str(item).strip()][:4]
        if isinstance(raw_controls, list)
        else []
    )
    controls_part = f" (controls: {', '.join(repr(item) for item in controls)})" if controls else ""
    named = f" ({label!r})" if label else ""
    if kind == "dialog":
        return (
            f"Blocked: an open dialog{named} covers the target{controls_part}. "
            "Dismiss it and try again."
        )
    if kind == "overlay":
        return (
            f"Blocked: an overlay{named} covers the target{controls_part}. "
            "Dismiss it and try again."
        )
    if kind == "element" and (role or label):
        desc = f"{role} ({label!r})" if role and label else (label or role)
        return (
            f"Blocked: the pointer target moved or became covered by {desc}{controls_part}. "
            "Dismiss it or observe again."
        )
    return fallback


async def blocked_click_reason(
    session: ReadySession, node: EnhancedDOMTreeNode, *, fallback: str = COVERED
) -> str:
    """Identify an obstructing dialog or overlay covering `node`, falling back to `fallback`."""
    try:
        raw = await call_on(session, node.backend_node_id, _COVERING_OVERLAY)
    except Exception:  # noqa: BLE001 - the target may have disappeared while identifying the cover
        return fallback
    return _format_overlay_reason(raw, fallback)


async def _glide_to_centre(
    centre: Callable[[str], Awaitable[str]], client: CDPClient, on: str, *, follow: int
) -> Reach:
    point = await centre("")
    if not point:
        return "unreachable"
    x, y = json.loads(point)
    pointer = Pointer(client, on, x, y)
    await pointer.glide(x, y)
    for followed in range(follow + 1):
        await asyncio.sleep(random.uniform(*REST_BEFORE_PRESS))
        now = await centre("")
        if now == point:
            return "reached"
        if not now or followed == follow:
            return "lost"
        point = now
        await pointer.glide(*json.loads(now))
    return "lost"


async def glide_onto(session: ReadySession, node: EnhancedDOMTreeNode) -> Reach:
    """Glide the pointer onto `node`'s centre before an ordinary click. "lost": the click would
    land elsewhere, so the caller refuses it (`COVERED`); "unreachable": a framed target, clicked
    as browser-use clicks it."""
    cdp = await session.cdp_client_for_node(node)
    with contextlib.suppress(Exception):
        await cdp.cdp_client.send.DOM.scrollIntoViewIfNeeded(
            params={"backendNodeId": node.backend_node_id}, session_id=cdp.session_id
        )

    async def centre(scroll: str) -> str:
        return await call_on(session, node.backend_node_id, CENTRE, scroll)

    reach = await _glide_to_centre(centre, cdp.cdp_client, cdp.session_id, follow=MOST_REAIMS)
    if reach == "unreachable" and await call_on(session, node.backend_node_id, _FRAMED) != "framed":
        return "lost"
    return reach


_FRAMED = "function() { return window !== window.top ? 'framed' : ''; }"


def _on_object(client: CDPClient, on: str, object_id: str) -> Callable[[str, str], Awaitable[str]]:
    async def call(declaration: str, argument: str) -> str:
        called = await client.send.Runtime.callFunctionOn(
            params={
                "functionDeclaration": declaration,
                "objectId": object_id,
                "arguments": [{"value": argument}],
                "returnByValue": True,
            },
            session_id=on,
        )
        return str(called["result"].get("value") or "")

    return call


async def glide_onto_object(client: CDPClient, on: str, object_id: str) -> Reach:
    """Glide the pointer onto the centre of element `object_id` of session `on` (a parked page's
    Send) and rest there; never followed: a Send that moved or got covered is "lost"."""
    call = _on_object(client, on, object_id)
    await call(CENTRE, "scroll")
    reach = await _glide_to_centre(lambda scroll: call(CENTRE, scroll), client, on, follow=0)
    if reach == "unreachable" and await call(_FRAMED, "") != "framed":
        return "lost"
    return reach


async def aimed_at_object(client: CDPClient, on: str, object_id: str) -> Pointer | None:
    """The pointer resting on the uncovered centre of element `object_id` of session `on`; None
    when the element moved or something covers it now."""
    point = await _on_object(client, on, object_id)(CENTRE, "")
    if not point:
        return None
    x, y = json.loads(point)
    if resting_on(on, (x, y)) != (x, y):
        return None
    return Pointer(client, on, x, y)


async def pointer(
    session: ReadySession,
    node: EnhancedDOMTreeNode,
    *,
    mode: str,
    modifiers: Sequence[str],
    check: Callable[[], Awaitable[None]],
    hold: float = 0.0,
    still: Callable[[], None] = lambda: None,
) -> None:
    """Move/click/hold an uncovered checked target; release held buttons even on cancellation.
    A hold keeps the button down `hold` seconds while `still` holds (`click_sequence`)."""
    page = await session.must_get_current_page()
    await refuse_filled_credentials(page)
    if await call_on(session, node.backend_node_id, SENSITIVE_ELEMENT) == "yes":
        raise RepTookOver("Credential fields require Take over and explicit Hand back.")
    point = await call_on(session, node.backend_node_id, CENTRE, "scroll")
    if not point:
        raise NotAllowed(
            await blocked_click_reason(
                session,
                node,
                fallback="That target is covered, off screen or in an unsupported frame/root.",
            )
        )
    x, y = json.loads(point)
    cdp = await session.cdp_client_for_node(node)
    pointer = Pointer(cdp.cdp_client, cdp.session_id, x, y, modifiers)

    async def before(count: int) -> None:
        if await call_on(session, node.backend_node_id, CENTRE, "") != point:
            raise NotAllowed(await blocked_click_reason(session, node))
        await refuse_filled_credentials(page)
        await check()

    async def aim() -> tuple[float, float] | None:
        nonlocal point
        now = await call_on(session, node.backend_node_id, CENTRE, "")
        if not now or now == point:
            return None
        point = now
        moved_x, moved_y = json.loads(now)
        return moved_x, moved_y

    await click_sequence(pointer, x, y, mode, before, hold=hold, still=still, aim=aim)
