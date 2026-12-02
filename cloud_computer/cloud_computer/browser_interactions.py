"""Guarded hover/click variants, element-centred drag input, scrolling and held-button cleanup."""

import asyncio
import contextlib
import json
import random
from collections.abc import Awaitable, Callable, Sequence
from typing import Literal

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
from cloud_computer.pointer_events import REAIMS, Pointer, click_sequence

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
        # The pointer reaching the source may open something over either end, as before a click.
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
    """Glide to `start`, run `arrived` (which raises to stop before any press), press there,
    move to `end` in ten steps holding the left button, release. Each move names the held button
    as well as the mask: Chrome starts an HTML5 drag only then (browser-use's own Mouse.move
    sends only the mask, so its drag_to never starts one)."""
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
# Seconds the pointer rests on its target before the check that lets the press go, as a person's
# hand does: a menu that opens on hover a moment later (many sites wait 100-300 ms) shows by then.
REST_BEFORE_PRESS = (0.2, 0.3)


async def _glide_to_centre(
    centre: Callable[[str], Awaitable[str]], client: CDPClient, on: str, *, follow: int
) -> Reach:
    """Glide onto the centre `centre("")` gives, rest a beat, then ask for it again: the pointer
    passing over or resting on the page may have opened something over it or moved it. A moved
    target is followed `follow` times at most, as a person's eye follows it."""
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
    """Glide the pointer onto `node`'s centre before an ordinary click, scrolled into view as the
    click itself would scroll it. "lost" means the click would land on something else, or be a
    script's click on a covered target, so the caller refuses it (`COVERED`): a target covered
    before the glide too. Only one in a frame, where `CENTRE` has no point, is "unreachable" (its
    click goes as browser-use clicks it)."""
    cdp = await session.cdp_client_for_node(node)
    with contextlib.suppress(Exception):
        await cdp.cdp_client.send.DOM.scrollIntoViewIfNeeded(
            params={"backendNodeId": node.backend_node_id}, session_id=cdp.session_id
        )

    async def centre(scroll: str) -> str:
        return await call_on(session, node.backend_node_id, CENTRE, scroll)

    reach = await _glide_to_centre(centre, cdp.cdp_client, cdp.session_id, follow=REAIMS)
    if reach == "unreachable" and await call_on(session, node.backend_node_id, _FRAMED) != "framed":
        return "lost"
    return reach


# Whether the element is in a frame, where `CENTRE` has no point for it.
_FRAMED = "function() { return window !== window.top ? 'framed' : ''; }"


def _on_object(client: CDPClient, on: str, object_id: str) -> Callable[[str, str], Awaitable[str]]:
    """Runs a function declaration, given one argument, on the element `object_id` of `on`."""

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
    """Glide the pointer onto the centre of the element `object_id` of session `on` (a parked
    page's Send), scrolled to the middle of the screen, and rest there a beat. Never followed: a
    Send that moved or got covered as the pointer reached it is "lost", and isn't clicked. One in
    a frame of the same site has no point here: "unreachable", and only then (its click goes as
    before)."""
    call = _on_object(client, on, object_id)
    await call(CENTRE, "scroll")
    reach = await _glide_to_centre(lambda scroll: call(CENTRE, scroll), client, on, follow=0)
    if reach == "unreachable" and await call(_FRAMED, "") != "framed":
        return "lost"
    return reach


async def aimed_at_object(client: CDPClient, on: str, object_id: str) -> Pointer | None:
    """The pointer resting on the uncovered centre of the element `object_id` of session `on`,
    where `glide_onto_object` left it, to press there at once; None when the element moved or
    something covers it now. The last check before the button goes down."""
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
        raise NotAllowed("That target is covered, off screen or in an unsupported frame/root.")
    x, y = json.loads(point)
    cdp = await session.cdp_client_for_node(node)
    pointer = Pointer(cdp.cdp_client, cdp.session_id, x, y, modifiers)

    async def before(count: int) -> None:
        if await call_on(session, node.backend_node_id, CENTRE, "") != point:
            raise NotAllowed(COVERED)
        await refuse_filled_credentials(page)
        await check()

    async def aim() -> tuple[float, float] | None:
        # Where the target went while the pointer glided to it, uncovered; None when it stayed
        # or is covered now (the press checks refuse that).
        nonlocal point
        now = await call_on(session, node.backend_node_id, CENTRE, "")
        if not now or now == point:
            return None
        point = now
        moved_x, moved_y = json.loads(now)
        return moved_x, moved_y

    await click_sequence(pointer, x, y, mode, before, hold=hold, still=still, aim=aim)
