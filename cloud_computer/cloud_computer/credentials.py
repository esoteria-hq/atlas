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
        async with asyncio.timeout(_check_budget(give_up_after)):
            stop = _retrying_stops_at(give_up_after)
            own = held.owned_by_target(target_id) if held and admit_own_fills else {}
            own_seen = await _check_frames(
                page, strict_shadow=strict_shadow, stop=stop, own=own, top_target=target_id
            )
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


def _check_budget(give_up_after: float) -> float:
    if (deadline := _DEADLINE.get()) is None:
        return give_up_after
    remaining = max(deadline - asyncio.get_running_loop().time(), 0.0)
    # Yield just before `within()`'s outer timeout so a stalled privacy check turns into
    # `RepTookOver` instead of an HTTP 504.
    headroom = min(0.05, remaining * 0.1)
    return min(give_up_after, remaining - headroom)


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
    page: TargetPage,
    *,
    strict_shadow: bool,
    stop: float,
    own: dict[str, frozenset[int]],
    top_target: str,
) -> bool:
    check = _FrameChecks(
        page._client,  # pyright: ignore[reportPrivateUsage] - browser_use's page keeps its CDP client private
        strict_shadow=strict_shadow,
        own=own,
        top_target=top_target,
    )
    try:
        return await check.run(page, stop=stop)
    finally:
        await check.close()


_MAX_FRAMES = 64
_MAX_TRANSPORT_FAILURES = 4
_OWN_GROUP = "atlas-own-fills"

type _DocKey = tuple[str, str, str]
type _ShadowKey = tuple[str, int]
type _FailureKey = tuple[str, ...]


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

    def docs(self) -> set[_DocKey]:
        return {
            (session_id, frame_id, loader_id)
            for session_id, surface in self.surfaces.items()
            for frame_id, loader_id in surface.local_docs
        }

    def shadows(self) -> set[_ShadowKey]:
        return {
            (session_id, root_id)
            for session_id, surface in self.surfaces.items()
            for root_id in surface.shadow_roots
        }


@dataclass
class _PassOutcome:
    checked_docs: set[_DocKey]
    audited_shadows: set[_ShadowKey]
    own_docs: set[_DocKey]
    errors: list[tuple[_FailureKey, Exception]]


def _raise_fatal(errors: list[tuple[object, Exception]]) -> None:
    for _, error in errors:
        if isinstance(error, _ProtectedInput):
            raise error
    for _, error in errors:
        if isinstance(error, _UncheckedSurface):
            raise error


def _drift_reason(
    tree: _LiveTree,
    after_docs: set[_DocKey],
    after_shadows: set[_ShadowKey],
    outcome: _PassOutcome,
) -> _PageChanged:
    if after_shadows - outcome.audited_shadows:
        return _PageChanged("A closed shadow surface changed.")
    unchecked = after_docs - outcome.checked_docs
    if any(fid not in tree.live_frames for _, fid, _ in unchecked):
        return _PageChanged("The embedded frame set changed.")
    if unchecked:
        return _PageChanged("A frame navigated.")
    return _PageChanged("The page changed during its privacy check.")


class _FrameChecks:
    def __init__(
        self,
        client: CDPClient,
        *,
        strict_shadow: bool,
        own: dict[str, frozenset[int]] | None = None,
        top_target: str = "",
    ) -> None:
        self.client = client
        self.strict_shadow = strict_shadow
        # A backend node number names an element only on its own target: each OOPIF numbers its
        # own, so `own` maps target_id (top page or iframe target) -> owned backend node IDs.
        self.own: dict[str, frozenset[int]] = own or {}
        self.top_target = top_target
        self.attached_targets: dict[str, str] = {}
        self._session_targets: dict[str, str] = {}
        self.world_contexts: dict[_DocKey, int] = {}

    async def run(self, page: TargetPage, *, stop: float) -> bool:
        top_failures = 0
        surface_failures: dict[_FailureKey, int] = {}
        stalls = 0
        drifts = 0
        tree: _LiveTree | None = None
        while True:
            if tree is None:
                tree, top_failures, stalls = await self._walk_or_wait(
                    page, stop=stop, top_failures=top_failures, stalls=stalls
                )
                if tree is None:
                    continue
                await self._prune_detached(tree.remote_ids)

            outcome = await self._inspect_tree(tree)
            _raise_fatal(list(outcome.errors))

            next_tree, top_failures, stalls = await self._walk_or_wait(
                page, stop=stop, top_failures=top_failures, stalls=stalls
            )
            if next_tree is None:
                tree = None
                continue
            await self._prune_detached(next_tree.remote_ids)

            after_docs = next_tree.docs()
            after_shadows = next_tree.shadows()
            if (
                not next_tree.incomplete
                and after_docs <= outcome.checked_docs
                and after_shadows <= outcome.audited_shadows
            ):
                return bool(outcome.own_docs & after_docs)

            tree, stalls, drifts = await self._retry_after_pass(
                tree,
                next_tree,
                outcome,
                after_docs=after_docs,
                after_shadows=after_shadows,
                surface_failures=surface_failures,
                stalls=stalls,
                drifts=drifts,
                stop=stop,
            )

    async def _walk_or_wait(
        self,
        page: TargetPage,
        *,
        stop: float,
        top_failures: int,
        stalls: int,
    ) -> tuple[_LiveTree | None, int, int]:
        try:
            top_session = await page.session_id
            tree = await self._walk(top_session)
        except (_ProtectedInput, _UncheckedSurface):
            raise
        except _PageChanged as error:
            stalls += 1
            pause = min(0.05 * stalls, 0.25)
            if asyncio.get_running_loop().time() + pause >= stop:
                raise error from None
            await asyncio.sleep(pause)
            return None, top_failures, stalls
        except Exception:
            top_failures += 1
            pause = min(0.5 * top_failures, 1.5)
            if (
                top_failures >= _MAX_TRANSPORT_FAILURES
                or asyncio.get_running_loop().time() + pause >= stop
            ):
                raise
            await asyncio.sleep(pause)
            return None, top_failures, stalls
        return tree, 0, stalls

    async def _retry_after_pass(
        self,
        tree: _LiveTree,
        next_tree: _LiveTree,
        outcome: _PassOutcome,
        *,
        after_docs: set[_DocKey],
        after_shadows: set[_ShadowKey],
        surface_failures: dict[_FailureKey, int],
        stalls: int,
        drifts: int,
        stop: float,
    ) -> tuple[_LiveTree | None, int, int]:
        next_incomplete: list[tuple[_FailureKey, Exception]] = [
            (("remote", fid), err) for fid, err in next_tree.incomplete
        ]
        all_errors = [*outcome.errors, *next_incomplete]
        _raise_fatal(list(all_errors))

        page_changes = [err for _, err in all_errors if isinstance(err, _PageChanged)]
        live_transport = self._live_transport_errors(all_errors, after_docs, next_tree)
        self._update_failure_counts(surface_failures, live_transport)

        if live_transport:
            max_failures = max(surface_failures[key] for key, _ in live_transport)
            if max_failures >= _MAX_TRANSPORT_FAILURES:
                raise live_transport[0][1]
            pause = min(0.5 * max_failures, 1.5)
            if asyncio.get_running_loop().time() + pause >= stop:
                raise live_transport[0][1]
            await asyncio.sleep(pause)
            return None, stalls, 0

        if page_changes:
            stalls += 1
            pause = min(0.05 * stalls, 0.25)
            if asyncio.get_running_loop().time() + pause >= stop:
                raise page_changes[0]
            await asyncio.sleep(pause)
            return None, stalls, 0

        reason = _drift_reason(tree, after_docs, after_shadows, outcome)
        drifts += 1
        if asyncio.get_running_loop().time() >= stop:
            raise reason
        await asyncio.sleep(0)
        return next_tree, 0, drifts

    def _live_transport_errors(
        self,
        all_errors: list[tuple[_FailureKey, Exception]],
        after_docs: set[_DocKey],
        next_tree: _LiveTree,
    ) -> list[tuple[_FailureKey, Exception]]:
        live: list[tuple[_FailureKey, Exception]] = []
        for key, err in all_errors:
            if isinstance(err, _PageChanged):
                continue
            if key[0] == "doc":
                doc_key: _DocKey = (key[1], key[2], key[3])
                if doc_key in after_docs:
                    live.append((key, err))
            elif key[0] == "remote" and key[1] in next_tree.live_frames:
                live.append((key, err))
        return live

    def _update_failure_counts(
        self,
        surface_failures: dict[_FailureKey, int],
        live_transport: list[tuple[_FailureKey, Exception]],
    ) -> None:
        failed_now = {key for key, _ in live_transport}
        for key in list(surface_failures):
            if key not in failed_now:
                del surface_failures[key]
        for key in failed_now:
            surface_failures[key] = surface_failures.get(key, 0) + 1

    async def close(self) -> None:
        sessions = list(self.attached_targets.values())
        self.attached_targets.clear()
        self._session_targets.clear()
        self.world_contexts.clear()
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
        self._session_targets[top_session_id] = self.top_target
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
        _raise_fatal(list(tree.incomplete))

    async def _walk_remote(self, frame_id: str, iframe_targets: set[str], tree: _LiveTree) -> None:
        child_session = self.attached_targets.get(frame_id)
        if child_session is None:
            # Execution-context IDs are per target: a remote frame's may collide with its parent's.
            attached = await self.client.send.Target.attachToTarget(
                params={"targetId": frame_id, "flatten": True}
            )
            child_session = attached["sessionId"]
            self.attached_targets[frame_id] = child_session
        self._session_targets[child_session] = frame_id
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
        self._session_targets.pop(child_session, None)
        self.world_contexts = {
            key: ctx for key, ctx in self.world_contexts.items() if key[0] != child_session
        }
        with contextlib.suppress(Exception):
            await self.client.send.Target.detachFromTarget(params={"sessionId": child_session})

    async def _prune_detached(self, active_remote_ids: set[str]) -> None:
        stale = [fid for fid in self.attached_targets if fid not in active_remote_ids]
        if stale:
            await asyncio.gather(*(self._drop_target(fid) for fid in stale))

    async def _inspect_tree(self, tree: _LiveTree) -> _PassOutcome:
        work = [
            (session_id, frame_id, loader_id, bool(surface.shadow_roots))
            for session_id, surface in tree.surfaces.items()
            for frame_id, loader_id in surface.local_docs
        ]
        results = await asyncio.gather(
            *(
                self._inspect_frame(session_id, frame_id, loader_id, audit_shadow=audit_shadow)
                for session_id, frame_id, loader_id, audit_shadow in work
            ),
            return_exceptions=True,
        )
        outcome = _PassOutcome(set(), set(), set(), [])
        for (session_id, frame_id, loader_id, _), result in zip(work, results, strict=True):
            doc_key: _DocKey = (session_id, frame_id, loader_id)
            if isinstance(result, BaseException):
                if not isinstance(result, Exception):
                    raise result
                outcome.errors.append((("doc", *doc_key), result))
                continue
            is_own, audited_roots = result
            outcome.checked_docs.add(doc_key)
            if is_own:
                outcome.own_docs.add(doc_key)
            outcome.audited_shadows.update((session_id, root) for root in audited_roots)
        return outcome

    async def _inspect_frame(
        self,
        session_id: str,
        frame_id: str,
        loader_id: str,
        *,
        audit_shadow: bool,
    ) -> tuple[bool, frozenset[int]]:
        doc_key: _DocKey = (session_id, frame_id, loader_id)
        context = self.world_contexts.get(doc_key)
        if context is None:
            world = await self.client.send.Page.createIsolatedWorld(
                params={"frameId": frame_id, "worldName": "atlas-credential-check"},
                session_id=session_id,
            )
            context = world["executionContextId"]
            self.world_contexts[doc_key] = context
        try:
            group = f"{_OWN_GROUP}-{frame_id}"
            own_nodes = self.own.get(self._session_targets.get(session_id, ""), frozenset())
            own = await self._own_in(session_id, context, group, own_nodes) if own_nodes else []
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
            audited_roots: frozenset[int] = frozenset()
            if audit_shadow:
                shadow, audited_roots = await credential_shadow.audit(
                    self.client, session_id, context
                )
                if shadow == "yes":
                    raise _ProtectedInput
                if shadow == "unknown":
                    raise _UncheckedSurface(
                        "a filled, unclassified control in a closed shadow surface"
                    )
            return value == "own", audited_roots
        except Exception:
            self.world_contexts.pop(doc_key, None)
            raise

    async def _own_in(
        self, session_id: str, context: int, group: str, nodes: frozenset[int]
    ) -> list[str]:
        found: list[str] = []
        for node in nodes:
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
