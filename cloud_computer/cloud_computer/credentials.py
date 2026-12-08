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
from contextlib import asynccontextmanager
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
    top_session = await page.session_id
    check = _FrameChecks(
        page._client,  # pyright: ignore[reportPrivateUsage] - browser_use's page keeps its CDP client private
        strict_shadow=strict_shadow,
        own=own,
        own_session=top_session,
    )
    try:
        return await check.run(page, stop=stop)
    finally:
        await check.close()


_MAX_FRAMES = 64
_MAX_TRANSPORT_FAILURES = 4
_OWN_GROUP = "atlas-own-fills"


class _ProtectedInput(Exception): ...


class _UncheckedSurface(Exception): ...


class _PageChanged(Exception): ...


@dataclass(frozen=True)
class _SessionSurface:
    local_docs: frozenset[tuple[str, str]]
    shadow_roots: frozenset[int]


@dataclass
class _LiveTree:
    surfaces: dict[str, _SessionSurface]
    live_frames: set[str]
    remote_ids: set[str]
    incomplete: list[tuple[str, Exception]]


def _raise_fatal(errors: list[tuple[str, Exception]]) -> None:
    for _, error in errors:
        if isinstance(error, _ProtectedInput):
            raise error
    for _, error in errors:
        if isinstance(error, _UncheckedSurface):
            raise error


class _FrameChecks:
    def __init__(
        self,
        client: CDPClient,
        *,
        strict_shadow: bool,
        own: frozenset[int] = frozenset(),
        own_session: str = "",
    ) -> None:
        self.client = client
        self.strict_shadow = strict_shadow
        # A backend node number names an element only on its own session: another process's
        # frame numbers its own.
        self.own, self.own_session = own, own_session
        self.own_seen = False
        self.attached_targets: dict[str, str] = {}
        self.verified_docs: set[tuple[str, str, str]] = set()
        self.verified_shadows: dict[str, set[int]] = {}
        self.seen_frames: set[str] = set()

    async def run(self, page: TargetPage, *, stop: float) -> bool:
        transport_failures = 0
        failing_frames: set[str] = set()
        stalls = 0
        last_reason: Exception = _PageChanged("The embedded frame set changed.")
        while True:
            try:
                top_session = await page.session_id
                tree = await self._walk(top_session)
            except (_ProtectedInput, _UncheckedSurface):
                raise
            except _PageChanged as error:
                last_reason = error
                transport_failures = 0
                failing_frames.clear()
                stalls += 1
                pause = min(0.05 * stalls, 0.25)
                if asyncio.get_running_loop().time() + pause >= stop:
                    raise last_reason from None
                await asyncio.sleep(pause)
                continue
            except Exception as error:
                last_reason = error
                transport_failures += 1
                pause = min(0.05 * transport_failures, 0.25)
                if (
                    transport_failures >= _MAX_TRANSPORT_FAILURES
                    or asyncio.get_running_loop().time() + pause >= stop
                ):
                    raise
                await asyncio.sleep(pause)
                continue

            await self._prune_detached(tree.remote_ids)

            if failing_frames and not (failing_frames & tree.live_frames):
                transport_failures = 0
                failing_frames.clear()

            unverified_docs, unverified_shadows = self._unverified(tree)
            if not tree.incomplete and not unverified_docs and not unverified_shadows:
                return self.own_seen

            inspect_errors: list[tuple[str, Exception]] = []
            if unverified_docs or unverified_shadows:
                inspect_errors = await self._inspect_pending(
                    tree, unverified_docs, unverified_shadows
                )

            all_errors = [*tree.incomplete, *inspect_errors]
            _raise_fatal(all_errors)

            if not all_errors:
                last_reason = self._change_reason(unverified_docs)
                self.seen_frames.update(tree.live_frames)
                transport_failures = 0
                failing_frames.clear()
                stalls = 0
                if asyncio.get_running_loop().time() >= stop:
                    raise last_reason
                continue

            self.seen_frames.update(tree.live_frames)
            page_changes = [err for _, err in all_errors if isinstance(err, _PageChanged)]
            transport = [(fid, err) for fid, err in all_errors if not isinstance(err, _PageChanged)]
            if transport:
                failing_frames = {fid for fid, _ in transport}
                transport_failures += 1
                if not page_changes and transport_failures >= _MAX_TRANSPORT_FAILURES:
                    raise transport[0][1]
            else:
                transport_failures = 0
                failing_frames.clear()

            if page_changes:
                last_reason = page_changes[0]
                stalls += 1
                pause = min(0.05 * stalls, 0.25)
            else:
                last_reason = transport[0][1]
                pause = min(0.03 * transport_failures, 0.25)

            if asyncio.get_running_loop().time() + pause >= stop:
                raise last_reason
            await asyncio.sleep(pause)

    async def close(self) -> None:
        sessions = list(self.attached_targets.values())
        self.attached_targets.clear()
        if not sessions:
            return
        with contextlib.suppress(Exception):
            async with asyncio.timeout(1.0):
                await asyncio.gather(
                    *(
                        self.client.send.Target.detachFromTarget(params={"sessionId": sid})
                        for sid in sessions
                    ),
                    return_exceptions=True,
                )

    async def _walk(self, top_session_id: str) -> _LiveTree:
        targets = await self.client.send.Target.getTargets()
        iframe_targets = {
            target["targetId"] for target in targets["targetInfos"] if target["type"] == "iframe"
        }
        tree = _LiveTree({}, set(), set(), [])
        await self._walk_session(top_session_id, iframe_targets, tree)
        return tree

    async def _walk_session(
        self, session_id: str, iframe_targets: set[str], tree: _LiveTree
    ) -> None:
        before, document = await asyncio.gather(
            self.client.send.Page.getFrameTree(session_id=session_id),
            self.client.send.DOM.getDocument(
                params={"depth": -1, "pierce": True}, session_id=session_id
            ),
        )
        shadow_roots, embedded = _surface(document)
        if shadow_roots and self.strict_shadow:
            raise _UncheckedSurface("a closed shadow surface on this page")
        root_frame_id = before["frameTree"]["frame"]["id"]
        all_local_docs = _documents(before["frameTree"])
        local_ids = {fid for fid, _ in all_local_docs}
        tree.live_frames.update(local_ids)
        tree.live_frames.update(embedded)
        if len(tree.live_frames) > _MAX_FRAMES:
            raise _UncheckedSurface("this page's unusually large frame set")
        remote_children = {
            fid
            for fid in (embedded | (local_ids - {root_frame_id}))
            if fid != root_frame_id and (fid not in local_ids or fid in iframe_targets)
        }
        local_docs = frozenset(
            (fid, lid) for fid, lid in all_local_docs if fid not in remote_children
        )
        tree.surfaces[session_id] = _SessionSurface(
            local_docs=local_docs,
            shadow_roots=frozenset(shadow_roots),
        )
        to_walk = sorted(remote_children - tree.remote_ids)
        tree.remote_ids.update(to_walk)
        if not to_walk:
            return
        results = await asyncio.gather(
            *(self._walk_remote(fid, iframe_targets, tree) for fid in to_walk),
            return_exceptions=True,
        )
        for fid, result in zip(to_walk, results, strict=True):
            if isinstance(result, BaseException):
                if not isinstance(result, Exception):
                    raise result
                tree.incomplete.append((fid, result))
        _raise_fatal(tree.incomplete)

    async def _walk_remote(self, frame_id: str, iframe_targets: set[str], tree: _LiveTree) -> None:
        child_session = self.attached_targets.get(frame_id)
        if child_session is None:
            # Execution-context IDs are per target: a remote frame's may collide with its parent's.
            attached = await self.client.send.Target.attachToTarget(
                params={"targetId": frame_id, "flatten": True}
            )
            child_session = attached["sessionId"]
            self.attached_targets[frame_id] = child_session
        try:
            await self._walk_session(child_session, iframe_targets, tree)
        except (_ProtectedInput, _UncheckedSurface, _PageChanged):
            raise
        except Exception:
            await self._drop_target(frame_id)
            raise

    async def _drop_target(self, frame_id: str) -> None:
        child_session = self.attached_targets.pop(frame_id, None)
        if child_session is None:
            return
        self.verified_docs = {doc for doc in self.verified_docs if doc[0] != child_session}
        self.verified_shadows.pop(child_session, None)
        with contextlib.suppress(Exception):
            await self.client.send.Target.detachFromTarget(params={"sessionId": child_session})

    async def _prune_detached(self, active_remote_ids: set[str]) -> None:
        stale = [fid for fid in self.attached_targets if fid not in active_remote_ids]
        if stale:
            await asyncio.gather(*(self._drop_target(fid) for fid in stale))

    def _unverified(
        self, tree: _LiveTree
    ) -> tuple[list[tuple[str, str, str]], dict[str, frozenset[int]]]:
        docs: list[tuple[str, str, str]] = []
        shadows: dict[str, frozenset[int]] = {}
        for session_id, surface in tree.surfaces.items():
            for frame_id, loader_id in surface.local_docs:
                key = (session_id, frame_id, loader_id)
                if key not in self.verified_docs:
                    docs.append(key)
            seen = self.verified_shadows.get(session_id, set())
            if surface.shadow_roots - seen:
                shadows[session_id] = surface.shadow_roots
        return docs, shadows

    def _change_reason(self, unverified_docs: list[tuple[str, str, str]]) -> _PageChanged:
        if unverified_docs:
            if self.seen_frames and any(
                fid not in self.seen_frames for _, fid, _ in unverified_docs
            ):
                return _PageChanged("The embedded frame set changed.")
            return _PageChanged("A frame navigated.")
        return _PageChanged("A closed shadow surface changed.")

    async def _inspect_pending(
        self,
        tree: _LiveTree,
        unverified_docs: list[tuple[str, str, str]],
        unverified_shadows: dict[str, frozenset[int]],
    ) -> list[tuple[str, Exception]]:
        doc_keys = set(unverified_docs)
        work: list[tuple[str, str, str, bool, bool]] = []
        for session_id, surface in tree.surfaces.items():
            audit_shadow = session_id in unverified_shadows
            for frame_id, loader_id in surface.local_docs:
                check_doc = (session_id, frame_id, loader_id) in doc_keys
                if check_doc or audit_shadow:
                    work.append((session_id, frame_id, loader_id, check_doc, audit_shadow))

        results = await asyncio.gather(
            *(
                self._inspect_frame(
                    session_id,
                    frame_id,
                    loader_id,
                    check_doc=check_doc,
                    audit_shadow=audit_shadow,
                )
                for session_id, frame_id, loader_id, check_doc, audit_shadow in work
            ),
            return_exceptions=True,
        )
        errors: list[tuple[str, Exception]] = []
        failed_sessions: set[str] = set()
        for (session_id, frame_id, _, _, _), result in zip(work, results, strict=True):
            if isinstance(result, BaseException):
                if not isinstance(result, Exception):
                    raise result
                failed_sessions.add(session_id)
                errors.append((frame_id, result))
        _raise_fatal(errors)
        for session_id, roots in unverified_shadows.items():
            if session_id not in failed_sessions:
                self.verified_shadows.setdefault(session_id, set()).update(roots)
        return errors

    async def _inspect_frame(
        self,
        session_id: str,
        frame_id: str,
        loader_id: str,
        *,
        check_doc: bool,
        audit_shadow: bool,
    ) -> None:
        world = await self.client.send.Page.createIsolatedWorld(
            params={"frameId": frame_id, "worldName": "atlas-credential-check"},
            session_id=session_id,
        )
        context = world["executionContextId"]
        if check_doc:
            group = f"{_OWN_GROUP}-{frame_id}"
            own = (
                await self._own_in(session_id, context, group)
                if session_id == self.own_session
                else []
            )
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
                        params={"objectGroup": group}, session_id=session_id
                    )
            value = result["result"].get("value")
            if value == "loading" and "exceptionDetails" not in result:
                raise _PageChanged("A frame is still loading.")
            if "exceptionDetails" in result or value not in {"yes", "no", "own"}:
                raise _UncheckedSurface("a frame's input fields")
            if value == "yes":
                raise _ProtectedInput
            self.own_seen = self.own_seen or value == "own"
            self.verified_docs.add((session_id, frame_id, loader_id))
        if audit_shadow:
            shadow = await credential_shadow.audit(self.client, session_id, context)
            if shadow == "yes":
                raise _ProtectedInput
            if shadow == "unknown":
                raise _UncheckedSurface("a filled, unclassified control in a closed shadow surface")

    async def _own_in(self, session_id: str, context: int, group: str) -> list[str]:
        found: list[str] = []
        for node in self.own:
            with contextlib.suppress(Exception):
                resolved = await self.client.send.DOM.resolveNode(
                    params={
                        "backendNodeId": node,
                        "executionContextId": context,
                        "objectGroup": group,
                    },
                    session_id=session_id,
                )
                if object_id := resolved["object"].get("objectId"):
                    found.append(object_id)
        return found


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
