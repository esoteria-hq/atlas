"""Pages a task's browser holds for the user's yes: parking one by its send button, then exact
field checks and guarded dispatch when it is sent, or letting go of or showing it."""

import asyncio
import json
from collections.abc import Callable

from browser_use.actor.element import Element
from browser_use.actor.page import Page as TargetPage

from cloud_computer.browser_errors import EXPIRED, TOOK_OVER_SENDING
from cloud_computer.browser_interactions import aimed_at_object, glide_onto_object
from cloud_computer.browser_startup import ReadySession as BrowserSession
from cloud_computer.contracts import SendOutcome
from cloud_computer.credentials import within
from cloud_computer.page_calls import evaluate, loaded
from cloud_computer.parking import (
    FIND,
    PUT_WORDS,
    READ_FIELDS,
    ParkedPage,
    Reloaded,
    what_changed,
)
from cloud_computer.pointer_events import Pointer

UNREACHED = "Atlas couldn't reach {} on the page, so nothing was sent"
COVERED_SEND = "Something covered {} as the pointer reached it, so nothing was sent"


async def send_on(
    parked: ParkedPage,
    page: TargetPage,
    session: BrowserSession,
    edits: dict[str, str],
    epoch: int,
    control_epoch: Callable[[], int],
    give_up_after: float,
) -> SendOutcome:
    """Check fields and dispatch once; direct and SDK-wrapped timeouts remain uncertain."""
    labels = {each.label for each in parked.fields}
    if missing := next((label for label in edits if label not in labels), None):
        detail = f"The page has no field {missing} to put your words in"
        return SendOutcome(outcome="changed", detail=detail)
    for each in parked.fields:
        if each.label in edits:
            if each.one_line and "\n" in edits[each.label]:
                detail = f"{each.label} holds one line"
                return SendOutcome(outcome="changed", detail=detail)
            try:
                put = await evaluate(page, PUT_WORDS, each.marker, edits[each.label])
            except Exception:  # noqa: BLE001 - the page raises whatever stopped it
                put = "false"
            if put == "gone":
                gone = f"{each.label} isn't on it any more"
                detail = f"The page changed after Atlas filled it ({gone})"
                return SendOutcome(outcome="changed", detail=detail)
            if put != "true":
                detail = f"The page wouldn't take your words in {each.label}"
                return SendOutcome(outcome="changed", detail=detail)
            each.value = edits[each.label]
    ends = asyncio.get_running_loop().time() + give_up_after
    try:
        # Nothing is clicked in here, so whatever stops it leaves the page not sent, and kept.
        async with within(give_up_after):
            button = await _not_as_parked(parked, page, epoch, control_epoch) or await _reach_send(
                parked, page, session, epoch, control_epoch
            )
    except Exception:  # noqa: BLE001 - Chrome raises whatever stopped it
        button = SendOutcome(outcome="changed", detail=UNREACHED.format(parked.button))
    left = ends - asyncio.get_running_loop().time()
    if isinstance(button, SendOutcome):
        return button
    if left <= 0:
        return SendOutcome(outcome="changed", detail=UNREACHED.format(parked.button))
    try:
        async with within(left):
            if isinstance(button, Pointer):
                # Pressed where the last check found Send, uncovered, a moment ago.
                async with button.held("left"):
                    pass
            else:
                await button.click()
            await loaded(page)
    except (TimeoutError, RuntimeError) as error:
        if isinstance(error, RuntimeError) and not isinstance(error.__cause__, TimeoutError):
            raise
        return SendOutcome(
            outcome="unknown",
            detail=f"Atlas clicked {parked.button}, but the page never settled.",
        )
    return SendOutcome(outcome="sent", detail=f"Clicked {parked.button} on {parked.title}.")


async def _reach_send(
    parked: ParkedPage,
    page: TargetPage,
    session: BrowserSession,
    epoch: int,
    control_epoch: Callable[[], int],
) -> Pointer | Element | SendOutcome:
    """Bring the parked page to the front and glide the pointer onto its Send, as a hand does,
    rest a beat, then check it all again: reaching Send may change the page (a hover card over a
    field, a menu over Send, one opening a moment later). The pointer on Send, checked just now,
    to press it; Send itself in a same-site frame, where there is no point, to click as before;
    or why it may not be pressed now."""
    # In front, where a click is drawn (and the user watching sees it go).
    await session.cdp_client.send.Target.activateTarget(params={"targetId": parked.target_id})
    found = await _marked_button(page, session, parked.parked_id)
    if found is None:
        return SendOutcome(outcome="expired", detail=EXPIRED)
    button, object_id = found
    on = await page.session_id
    reach = await glide_onto_object(session.cdp_client, on, object_id)
    if stopped := await _not_as_parked(parked, page, epoch, control_epoch):
        return stopped
    if reach == "unreachable":
        return button
    covered = SendOutcome(outcome="changed", detail=COVERED_SEND.format(parked.button))
    if reach == "lost":
        return covered
    return await aimed_at_object(session.cdp_client, on, object_id) or covered


async def _not_as_parked(
    parked: ParkedPage, page: TargetPage, epoch: int, control_epoch: Callable[[], int]
) -> SendOutcome | None:
    """Why the parked page may not be sent now (it reloaded, its fields changed, or the user
    took over); None when it is as the user approved it."""
    try:
        changed = what_changed(parked, await evaluate(page, READ_FIELDS, parked.parked_id))
    except Reloaded:
        return SendOutcome(outcome="expired", detail=EXPIRED)
    if changed is not None:
        detail = f"The page changed after Atlas filled it ({changed})"
        return SendOutcome(outcome="changed", detail=detail)
    if control_epoch() != epoch:
        return SendOutcome(outcome="changed", detail=TOOK_OVER_SENDING)
    return None


async def _marked_button(
    page: TargetPage, session: BrowserSession, parked_id: str
) -> tuple[Element, str] | None:
    """The parked page's marked button, wherever in the page it is (`parking.FIND`: in a shadow
    root or a frame from the same site too), and its object id there; None when it is gone."""
    on = await page.session_id
    selector = json.dumps(f'[data-atlas-button="{parked_id}"]')
    found = await session.cdp_client.send.Runtime.evaluate(
        params={"expression": f"({FIND})({selector})"}, session_id=on
    )
    object_id = found["result"].get("objectId")
    if object_id is None:
        return None
    node = await session.cdp_client.send.DOM.describeNode(
        params={"objectId": object_id}, session_id=on
    )
    return await page.get_element(node["node"]["backendNodeId"]), object_id
