"""Credential-surface checks return only a flag, including frames and shadow roots.

Payment card fields count too
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md);
a page whose only filled fields are the private fill's own reads with their values hidden
(docs/adr/2026-10-29-a-page-holding-only-atlas-fills-can-be-read-hidden-and-submitted.md).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from cloud_computer import credential_shadow, held_fills
from cloud_computer.browser_errors import FilledFields, PageStuck, RepTookOver
from cloud_computer.page_scripts import called, method

if TYPE_CHECKING:
    from browser_use.actor.page import Page as TargetPage
    from cdp_use import CDPClient
    from cdp_use.cdp.page.types import FrameTree

_IN_PAGE = ("credential_fields.js", "credentials.js")
_SHOWS = called("shows", *_IN_PAGE)
FRAME_CHECK = called("frameCheck", *_IN_PAGE)
SIGN_IN_SHOWN = called("signInShown", *_IN_PAGE)
SENSITIVE_ELEMENT = method("sensitiveElement", *_IN_PAGE)
FOCUSED = called("focusedSensitive", *_IN_PAGE)


_DEADLINE: ContextVar[float | None] = ContextVar("browser_action_deadline", default=None)
# One wait inside a browser action (settling, or a privacy check's retries) takes at most this
# share of the time left, so the action and its other check still fit and the page is refused in
# words, not a timeout.
ONE_WAIT_SHARE_OF_TIME_LEFT = 0.5


@asynccontextmanager
async def within(seconds: float) -> AsyncGenerator[None]:
    """A browser action bounded to `seconds`, its privacy checks sharing that time."""
    token = _DEADLINE.set(asyncio.get_running_loop().time() + seconds)
    try:
        async with asyncio.timeout(seconds):
            yield
    except asyncio.CancelledError:
        task = asyncio.current_task()
        if task is not None and task.cancelling():
            raise
        raise PageStuck("Chrome interrupted the operation. Read the page again.") from None
    finally:
        _DEADLINE.reset(token)


async def refuse_filled_credentials(
    page: TargetPage,
    *,
    strict_shadow: bool = False,
    give_up_after: float = 25,
    admit_own_fills: bool = False,
) -> None:
    """Check every frame through Chrome, returning no page content across this boundary. With
    `admit_own_fills`, fields the private fill typed in may hold their values (a text read or an
    action, whose answer `answer_hiding` hides them from); any other filled protected field
    still refuses. A page found with no protected field holding a value is cleared of the
    private fill's record (`HeldFills.cleared`)."""
    target_id = str(getattr(page, "_target_id", ""))
    held = held_fills.of(page)
    own_seen = False
    shown = False
    try:
        async with asyncio.timeout(give_up_after):
            stop = _retrying_stops_at(give_up_after)
            own = held.owned(target_id) if held and admit_own_fills else frozenset[int]()
            own_seen = await _check_frames(page, strict_shadow=strict_shadow, stop=stop, own=own)
            if held and not own_seen:
                shown = await _shows(page, held.secrets(target_id))
    except TimeoutError as error:
        raise RepTookOver(
            "The page privacy check did not finish in time. No page content was captured. "
            "Read it again, or use another public source."
        ) from error
    except _ProtectedInput as error:
        raise FilledFields(
            "This page contains filled credential or payment fields. "
            "Use Take over to handle private input, then explicitly Hand back."
        ) from error
    except _UncheckedSurface as error:
        raise RepTookOver(
            f"Atlas could not inspect {error}. No page content was captured. "
            "Use another public source, or Take over if human interaction is needed."
        ) from error
    except _PageChanged as error:
        reason = {
            "A frame is still loading.": "A frame is still loading. ",
            "A frame navigated.": "A frame navigated during its privacy check. ",
            "The embedded frame set changed.": "The embedded frame set changed. ",
            "A closed shadow surface changed.": (
                "A closed shadow surface changed during its privacy check. "
            ),
            "An embedded frame has no inspectable document yet.": (
                "An embedded frame has no inspectable document yet. "
            ),
        }.get(str(error), "The page changed during its privacy check. ")
        raise RepTookOver(
            reason + "No page content was captured. "
            "Read it again after loading, or use another public source."
        ) from error
    except Exception as error:
        raise RepTookOver(
            "Atlas could not verify every frame on this page. No page content was captured. "
            "Use another public source, or Take over if human interaction is needed."
        ) from error
    if not held or own_seen:
        return
    if not shown:
        held.cleared(target_id)
    elif not admit_own_fills:
        raise RepTookOver(
            "This page may still show a secret Atlas filled privately (in its address, its text or "
            "another field), so no picture or other capture is made of it. Read it with "
            "ReadPageElements, where it reads hidden, or open another page."
        )


def _retrying_stops_at(give_up_after: float) -> float:
    now = asyncio.get_running_loop().time()
    time_left = give_up_after
    if (deadline := _DEADLINE.get()) is not None:
        time_left = min(time_left, max(deadline - now, 0))
    return now + time_left * ONE_WAIT_SHARE_OF_TIME_LEFT


async def _shows(page: TargetPage, values: list[str]) -> bool:
    if not values:
        return False
    client = page._client  # pyright: ignore[reportPrivateUsage] - browser_use's page keeps its CDP client private
    session_id = await page.session_id
    try:
        tree = await client.send.Page.getFrameTree(session_id=session_id)
        world = await client.send.Page.createIsolatedWorld(
            params={"frameId": tree["frameTree"]["frame"]["id"], "worldName": "atlas-held-fills"},
            session_id=session_id,
        )
        answer = await client.send.Runtime.evaluate(
            params={
                "expression": f"({_SHOWS})({json.dumps(values)})",
                "contextId": world["executionContextId"],
                "returnByValue": True,
            },
            session_id=session_id,
        )
    except Exception:  # noqa: BLE001 - a page that can't be looked in may show them
        return True
    return answer["result"].get("value") != "no"


async def _check_frames(
    page: TargetPage, *, strict_shadow: bool, stop: float, own: frozenset[int]
) -> bool:
    attempt = 0
    while True:
        try:
            async with AsyncExitStack() as attached:
                session_id = await page.session_id
                check = _FrameChecks(
                    page._client,  # pyright: ignore[reportPrivateUsage] - browser_use's page keeps its CDP client private
                    attached,
                    strict_shadow=strict_shadow,
                    own=own,
                    own_session=session_id,
                )
                await check.inspect(session_id)
                await check.verify()
            return check.own_seen
        except (_ProtectedInput, _UncheckedSurface):
            raise
        except Exception as error:
            # Widgets and ad frames replace their Chrome frame or context mid-check.
            attempt += 1
            pause = min(0.5 * attempt, 1.5)
            changed = isinstance(error, _PageChanged)
            if (not changed and attempt == 4) or asyncio.get_running_loop().time() + pause >= stop:
                raise
            await asyncio.sleep(pause)


_OWN_GROUP = "atlas-own-fills"


class _ProtectedInput(Exception): ...


class _UncheckedSurface(Exception): ...


class _PageChanged(Exception): ...


@dataclass(frozen=True)
class _CheckedDocument:
    session_id: str
    documents: set[tuple[str, str]]
    embedded: set[str]
    shadow_roots: set[int]


class _FrameChecks:
    def __init__(
        self,
        client: CDPClient,
        attached: AsyncExitStack,
        *,
        strict_shadow: bool,
        own: frozenset[int] = frozenset(),
        own_session: str = "",
    ) -> None:
        self.client = client
        self.attached = attached
        self.checked: list[_CheckedDocument] = []
        self.frames: set[str] = set()
        self.strict_shadow = strict_shadow
        self.shadow_sessions: set[str] = set()
        # A backend node number names an element only on its own session: another process's
        # frame numbers its own.
        self.own, self.own_session = own, own_session
        self.own_seen = False

    async def inspect(self, session_id: str) -> None:
        before = await self.client.send.Page.getFrameTree(session_id=session_id)
        document = await self.client.send.DOM.getDocument(
            params={"depth": -1, "pierce": True}, session_id=session_id
        )
        shadow_roots, embedded = _surface(document)
        if shadow_roots and self.strict_shadow:
            raise _UncheckedSurface("a closed shadow surface on this page")
        if shadow_roots:
            self.shadow_sessions.add(session_id)
        local_frames = _frames(before["frameTree"])
        frames = list(dict.fromkeys([*local_frames, *sorted(embedded)]))
        self.frames.update(frames)
        if len(self.frames) > 64:
            raise _UncheckedSurface("this page's unusually large frame set")
        self.checked.append(
            _CheckedDocument(session_id, _documents(before["frameTree"]), embedded, shadow_roots)
        )
        for frame in frames:
            if frame not in local_frames:
                await self.inspect_target(frame)
            else:
                await self.inspect_frame(session_id, frame, may_attach=frame != frames[0])

    async def verify(self) -> None:
        for checked in self.checked:
            tree = await self.client.send.DOM.getDocument(
                params={"depth": -1, "pierce": True}, session_id=checked.session_id
            )
            after = await self.client.send.Page.getFrameTree(session_id=checked.session_id)
            shadow_roots, embedded = _surface(tree)
            if checked.shadow_roots != shadow_roots:
                raise _PageChanged("A closed shadow surface changed.")
            if checked.documents != _documents(after["frameTree"]):
                raise _PageChanged("A frame navigated.")
            if checked.embedded != embedded:
                raise _PageChanged("The embedded frame set changed.")

    async def inspect_frame(self, session_id: str, frame_id: str, *, may_attach: bool) -> None:
        if may_attach:
            targets = await self.client.send.Target.getTargets()
            if any(
                target["targetId"] == frame_id and target["type"] == "iframe"
                for target in targets["targetInfos"]
            ):
                await self.inspect_target(frame_id)
                return
        try:
            world = await self.client.send.Page.createIsolatedWorld(
                params={"frameId": frame_id, "worldName": "atlas-credential-check"},
                session_id=session_id,
            )
        except Exception:
            if not may_attach:
                raise
            await self.inspect_target(frame_id)
            return
        context = world["executionContextId"]
        own = await self._own_in(session_id, context) if session_id == self.own_session else []
        try:
            result = await self.client.send.Runtime.callFunctionOn(
                params={
                    "functionDeclaration": FRAME_CHECK,
                    "executionContextId": context,
                    "arguments": [{"objectId": each} for each in own],
                    "returnByValue": True,
                },
                session_id=session_id,
            )
        finally:
            if own:
                await self.client.send.Runtime.releaseObjectGroup(
                    params={"objectGroup": _OWN_GROUP}, session_id=session_id
                )
        value = result["result"].get("value")
        if value == "loading" and "exceptionDetails" not in result:
            raise _PageChanged("A frame is still loading.")
        if "exceptionDetails" in result or value not in {"yes", "no", "own"}:
            raise _UncheckedSurface("a frame's input fields")
        if value == "yes":
            raise _ProtectedInput
        self.own_seen = self.own_seen or value == "own"
        if session_id in self.shadow_sessions:
            shadow = await credential_shadow.audit(
                self.client, session_id, world["executionContextId"]
            )
            if shadow == "yes":
                raise _ProtectedInput
            if shadow == "unknown":
                raise _UncheckedSurface("a filled, unclassified control in a closed shadow surface")

    async def _own_in(self, session_id: str, context: int) -> list[str]:
        found: list[str] = []
        for node in self.own:
            with contextlib.suppress(Exception):
                resolved = await self.client.send.DOM.resolveNode(
                    params={
                        "backendNodeId": node,
                        "executionContextId": context,
                        "objectGroup": _OWN_GROUP,
                    },
                    session_id=session_id,
                )
                if object_id := resolved["object"].get("objectId"):
                    found.append(object_id)
        return found

    async def inspect_target(self, frame_id: str) -> None:
        # Execution-context IDs are per target: a remote frame's may collide with its parent's.
        attached = await self.client.send.Target.attachToTarget(
            params={"targetId": frame_id, "flatten": True}
        )
        self.attached.push_async_callback(
            self.client.send.Target.detachFromTarget,
            params={"sessionId": attached["sessionId"]},
        )
        await self.inspect(attached["sessionId"])


def _frames(tree: FrameTree) -> list[str]:
    return [
        tree["frame"]["id"],
        *[f for child in tree.get("childFrames", []) for f in _frames(child)],
    ]


def _documents(tree: FrameTree) -> set[tuple[str, str]]:
    return {
        (tree["frame"]["id"], tree["frame"]["loaderId"]),
        *(document for child in tree.get("childFrames", []) for document in _documents(child)),
    }


def _surface(document: object) -> tuple[set[int], set[str]]:
    roots: set[int] = set()
    frames: set[str] = set()
    stack: list[object] = [document]
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack.extend(cast(list[object], node))
            continue
        if not isinstance(node, dict):
            continue
        values = cast(dict[str, object], node)
        if values.get("shadowRootType") == "closed":
            identity = values.get("backendNodeId")
            if not isinstance(identity, int):
                raise ValueError("A closed shadow document cannot be identified.")
            roots.add(identity)
        name = values.get("nodeName")
        if name == "FENCEDFRAME":
            raise _UncheckedSurface("a fenced frame on this page")
        if name in {"IFRAME", "FRAME"}:
            frame = values.get("frameId")
            if not isinstance(frame, str) or not frame:
                raise _PageChanged("An embedded frame has no inspectable document yet.")
            frames.add(frame)
        stack.extend(values.values())
    return roots, frames
