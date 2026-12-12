"""Private fill: type values the engine holds in memory into a page's fields, answering only a
receipt per field (docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md,
docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md).
"""

import asyncio
import contextlib
import json
import re
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Literal, cast

from cdp_use.cdp.input.commands import DispatchKeyEventParameters
from cdp_use.cdp.library import CDPLibrary
from cdp_use.cdp.runtime.commands import EvaluateParameters

from cloud_computer import credential_shadow
from cloud_computer.browser_errors import BrowserRefusal, ElementGone
from cloud_computer.contracts import (
    FieldCheck,
    FieldReceipt,
    PrivateField,
    PrivateFillReceipt,
    PrivateFillRequest,
    PrivatePreflight,
    PrivatePreflightRequest,
)
from cloud_computer.contracts_private_fill import (
    SECRET_KINDS,
    FieldKind,
    FillReason,
    FillTarget,
    page_origin,
)
from cloud_computer.held_fills import HeldFills
from cloud_computer.page_scripts import called, method


class WrongSite(BrowserRefusal):
    status = 409


class LeftSite(Exception):
    """The page in front is no longer on the fill's site: another document loaded since."""


_GROUP = "atlas-private-fill"


_DETAILS: dict[FillReason, str] = {
    "closed_shadow_root": (
        "The field is in a part of the page closed to Atlas (a closed shadow root), so nothing "
        "was typed in it: take over to fill it."
    ),
    "other_site_frame": (
        "The field is in a frame from another site, so nothing was typed in it: take over to "
        "fill it."
    ),
    "not_a_field": "That isn't a field Atlas can type in, so nothing was typed in it.",
    "not_a_password_field": (
        "That isn't a password field, so the password wasn't typed in it: a password goes only "
        "into a field that hides it. Point it at the page's password field."
    ),
    "not_for_secrets": (
        "That is a search box or a text area, whose words a page may show or send on, so the "
        "secret wasn't typed in it. Point it at the field the page asks for it in."
    ),
    "one_line": "The value has a line break and the field holds one line, so nothing was typed.",
    "not_taken": "The field wouldn't take the value, so it was left empty: take over to fill it.",
    "left_site": (
        "The page moved to another site during the fill, so nothing more was typed: read the "
        "page again before filling."
    ),
}
_MISSING = "Atlas couldn't find this field on the page, so nothing was typed in it."

_IN_PAGE = ("private_fill.js",)
_LOCATE = called("locate", *_IN_PAGE)
_IN_ROOT = method("inRoot", *_IN_PAGE)
MARK_ELEMENT = method("markElement", *_IN_PAGE)
_PROTECT = called("protect", *_IN_PAGE)
_MARKED = called("marked", *_IN_PAGE)
_BEFORE = called("rememberFields", *_IN_PAGE)
_UNDO = called("undo", *_IN_PAGE)
UNMARK = called("unmark", *_IN_PAGE)
FOCUS = called("focusMarked", *_IN_PAGE)
_TYPE = called("typeInMarked", *_IN_PAGE)
_HOLDS = called("holdsValue", *_IN_PAGE)
_MARKED_SPLIT = called("markedSplit", *_IN_PAGE)
_PREPARE_SPLIT = called("prepareSplit", *_IN_PAGE)
_FOCUS_SPLIT = called("focusSplitBox", *_IN_PAGE)
_KEY_SPLIT = called("keySplitChar", *_IN_PAGE)
_HOLDS_SPLIT = called("holdsSplit", *_IN_PAGE)
_SPLIT_STEP_DELAY = 0.05

_MAX_FRAMES = 64
_SAME_ORIGIN = (
    "(() => { try { return Boolean(window.parent.document); } catch (_) { return false; } })()"
)
_LEFT = "atlas-private-fill: left the site"


@dataclass(frozen=True)
class _ChildFrame:
    """Where a child-frame UnloggedPage runs: its top session for origin checks, optional
    isolated world context for same-process frames, and iframe target ID for OOPIFs."""

    top_session_id: str
    context_id: int | None = None
    target_id: str | None = None


@dataclass
class _FrameCollector:
    """State accumulated while attaching cross-origin child frames under one page."""

    separate: set[str]
    seen: set[str]
    attached_sessions: list[str]
    frames: list["UnloggedPage"]


class UnloggedPage:
    """A page spoken to over Chrome's protocol directly: browser-use's evaluate logs a script's
    arguments, here private values. Given a `site`, every script first checks the top page is
    still on it, in the same step (or on the top session first for a cross-origin child frame),
    and raises LeftSite when it isn't."""

    def __init__(
        self,
        send: CDPLibrary,
        session_id: str,
        *,
        site: str = "",
        child: _ChildFrame | None = None,
    ) -> None:
        self._send, self._session_id, self._site = send, session_id, site
        self._child = child

    @property
    def target_id(self) -> str | None:
        """Chrome's iframe target ID for an OOPIF handle; None on the top session."""
        return self._child.target_id if self._child else None

    @property
    def _top_session_id(self) -> str:
        return self._child.top_session_id if self._child else self._session_id

    @property
    def _context_id(self) -> int | None:
        return self._child.context_id if self._child else None

    def _is_child(self) -> bool:
        return self._child is not None

    def anywhere(self) -> "UnloggedPage":
        """This page without the site check, for scripts that carry no private value."""
        return UnloggedPage(self._send, self._session_id, child=self._child)

    async def evaluate(self, script: str, *args: str) -> str:
        """`script` (a function) called with `args`; what it returned, or "" if it threw.
        LeftSite, nothing run, when the page is no longer on the site."""
        value = await self._returned(f"({script})({', '.join(json.dumps(each) for each in args)})")
        if value == _LEFT:
            raise LeftSite
        return value if isinstance(value, str) else json.dumps(value)

    async def _verify_top_site(self) -> None:
        params: EvaluateParameters = {
            "expression": f"window.location.origin === {json.dumps(self._site)}",
            "returnByValue": True,
        }
        answer = await self._send.Runtime.evaluate(params=params, session_id=self._top_session_id)
        if answer["result"].get("value") is not True:
            raise LeftSite

    async def _returned(self, call: str) -> object:
        if self._site:
            if self._is_child():
                await self._verify_top_site()
            else:
                call = (
                    f"(window.top.location.origin === {json.dumps(self._site)}"
                    f" ? {call} : '{_LEFT}')"
                )
        params: EvaluateParameters = {"expression": call, "returnByValue": True}
        if self._context_id is not None:
            params["contextId"] = self._context_id
        answer = await self._send.Runtime.evaluate(params=params, session_id=self._session_id)
        return answer["result"].get("value", "")

    async def press_enter(self) -> None:
        for kind in ("keyDown", "keyUp"):
            params: DispatchKeyEventParameters = {
                "type": kind,
                "key": "Enter",
                "code": "Enter",
                "windowsVirtualKeyCode": 13,
                "nativeVirtualKeyCode": 13,
            }
            if kind == "keyDown":
                params["text"] = "\r"
            await self._send.Input.dispatchKeyEvent(params=params, session_id=self._session_id)

    async def backend_node(self, key: str, *, split_index: int | None = None) -> int | None:
        """Chrome's backend node of the field marked `key` (or its split box `split_index`),
        which no page script can move."""
        send, on = self._send, self._session_id
        expression = (
            f"({_MARKED})({json.dumps(key)})"
            if split_index is None
            else f"({_MARKED_SPLIT})({json.dumps(key)}, {json.dumps(str(split_index))})"
        )
        if self._site:
            if self._is_child():
                await self._verify_top_site()
            else:
                expression = (
                    f"(window.top.location.origin === {json.dumps(self._site)}"
                    f" ? {expression} : null)"
                )
        params: EvaluateParameters = {"expression": expression, "objectGroup": _GROUP}
        if self._context_id is not None:
            params["contextId"] = self._context_id
        try:
            answer = await send.Runtime.evaluate(params=params, session_id=on)
            object_id = answer["result"].get("objectId")
            if not object_id:
                return None
            described = await send.DOM.describeNode(params={"objectId": object_id}, session_id=on)
            return described["node"]["backendNodeId"]
        finally:
            await send.Runtime.releaseObjectGroup(params={"objectGroup": _GROUP}, session_id=on)

    @contextlib.asynccontextmanager
    async def child_frames(self) -> AsyncGenerator[list["UnloggedPage"]]:
        """Attach to cross-origin child frames (OOPIFs via Target.attachToTarget and same-process
        frames via Page.createIsolatedWorld), yielding a handle per frame and detaching all
        attached targets on exit."""
        send = self._send
        collector = _FrameCollector(set(), set(), [], [])
        try:
            targets = await send.Target.getTargets()
            collector.separate = {
                each["targetId"] for each in targets["targetInfos"] if each["type"] == "iframe"
            }
            with contextlib.suppress(Exception):
                await self._collect_frames(self._session_id, self.target_id, collector)
            yield collector.frames
        finally:
            for child_session in collector.attached_sessions:
                with contextlib.suppress(Exception):
                    await send.Target.detachFromTarget(params={"sessionId": child_session})

    async def _collect_frames(
        self, session_id: str, owner_target: str | None, collector: _FrameCollector
    ) -> None:
        send = self._send
        document = await send.DOM.getDocument(
            params={"depth": -1, "pierce": True}, session_id=session_id
        )
        for frame_id in _frame_ids(document):
            if frame_id in collector.seen or len(collector.seen) >= _MAX_FRAMES:
                continue
            collector.seen.add(frame_id)
            if frame_id in collector.separate:
                with contextlib.suppress(Exception):
                    attached = await send.Target.attachToTarget(
                        params={"targetId": frame_id, "flatten": True}
                    )
                    child_session = attached["sessionId"]
                    collector.attached_sessions.append(child_session)
                    child = _ChildFrame(self._top_session_id, target_id=frame_id)
                    collector.frames.append(
                        UnloggedPage(send, child_session, site=self._site, child=child)
                    )
                    await self._collect_frames(child_session, frame_id, collector)
            else:
                with contextlib.suppress(Exception):
                    world = await send.Page.createIsolatedWorld(
                        params={"frameId": frame_id, "worldName": _GROUP}, session_id=session_id
                    )
                    context_id = world["executionContextId"]
                    probe = await send.Runtime.evaluate(
                        params={
                            "expression": _SAME_ORIGIN,
                            "contextId": context_id,
                            "returnByValue": True,
                        },
                        session_id=session_id,
                    )
                    if probe["result"].get("value") is True:
                        continue
                    child = _ChildFrame(
                        self._top_session_id, context_id=context_id, target_id=owner_target
                    )
                    collector.frames.append(
                        UnloggedPage(send, session_id, site=self._site, child=child)
                    )

    async def holds_unreachable(
        self, how: str, target: str, frames: Sequence["UnloggedPage"] = ()
    ) -> FillReason | None:
        """Whether the field a selector or label names is behind a closed shadow root on the page
        or any attached child frame, where Atlas refuses to type; None otherwise."""
        sessions: list[str] = [self._session_id]
        for frame in frames:
            if frame._session_id not in sessions:
                sessions.append(frame._session_id)
        for session_id in sessions:
            with contextlib.suppress(Exception):
                document = await self._send.DOM.getDocument(
                    params={"depth": -1, "pierce": True}, session_id=session_id
                )
                for backend_node_id in credential_shadow.roots(document):
                    with contextlib.suppress(Exception):
                        if await self._in_root(session_id, backend_node_id, how, target):
                            return "closed_shadow_root"
        return None

    async def _in_root(self, session_id: str, backend_node_id: int, how: str, target: str) -> bool:
        send = self._send
        root = await send.DOM.resolveNode(
            params={"backendNodeId": backend_node_id, "objectGroup": _GROUP}, session_id=session_id
        )
        try:
            called = await send.Runtime.callFunctionOn(
                params={
                    "functionDeclaration": _IN_ROOT,
                    "objectId": root["object"].get("objectId", ""),
                    "arguments": [{"value": how}, {"value": target}],
                    "returnByValue": True,
                },
                session_id=session_id,
            )
        finally:
            await send.Runtime.releaseObjectGroup(
                params={"objectGroup": _GROUP}, session_id=session_id
            )
        return called["result"].get("value") == "yes"


def _frame_ids(node: object) -> list[str]:
    if isinstance(node, list):
        return [frame for child in cast(list[object], node) for frame in _frame_ids(child)]
    if not isinstance(node, dict):
        return []
    values = cast(dict[str, object], node)
    own = values.get("frameId") if values.get("nodeName") in ("IFRAME", "FRAME") else None
    inner = [frame for value in values.values() for frame in _frame_ids(value)]
    return ([own] if isinstance(own, str) and own else []) + inner


@dataclass(frozen=True)
class Typing:
    """A value bound for the field marked `key`: what to type, how to compare what the field
    then holds ("digits" or "exact"), each value it may hold once it took it, and the kind of
    value it is ("" for none), which the field must still fit as it is typed."""

    key: str
    typed: str
    how: Literal["digits", "exact"]
    held: tuple[str, ...]
    kind: str = ""


class Unfit(Exception):
    """The field no longer fits the kind of value bound for it; nothing was typed."""

    def __init__(self, reason: FillReason) -> None:
        super().__init__(reason)
        self.reason: FillReason = reason


_UNFIT: frozenset[str] = frozenset({"not_a_password_field", "not_for_secrets"})


async def type_in(
    chrome: UnloggedPage, typing: Typing, *, may_type: Callable[[], None] = lambda: None
) -> bool:
    """Type into the field marked `typing.key`, and nowhere else; whether it then holds the
    value. Unfit, nothing typed, when the field no longer fits `typing.kind`. `may_type` is
    called once the value may reach the page, before anything is typed. Call it hushed."""
    focused = await chrome.evaluate(FOCUS, typing.key, "select", typing.kind)
    if focused in _UNFIT:
        raise Unfit(cast(FillReason, focused))
    may_type()
    if focused == "yes":
        typed = await chrome.evaluate(_TYPE, typing.key, typing.typed, typing.kind)
        if typed in _UNFIT:
            raise Unfit(cast(FillReason, typed))
    for each in typing.held:
        if await chrome.evaluate(_HOLDS, typing.key, each, typing.how, typing.kind) == "yes":
            return True
    return (
        typing.how == "exact"
        and await chrome.evaluate(_HOLDS, typing.key, typing.typed, "force", typing.kind) == "yes"
    )


type MarkElement = Callable[[int, str], Awaitable[str]]
type MarkField = Callable[[int, str, FieldKind], Awaitable[str]]


@dataclass
class _FillSession:
    """One fill or preflight pass's shared page handle, attached frames, and cleanup list."""

    chrome: UnloggedPage
    frames: Sequence[UnloggedPage]
    mark_element: MarkField
    touched: list[UnloggedPage]
    held: HeldFills | None = None
    target_id: str = ""

    def note_touched(self, frame: UnloggedPage) -> None:
        if frame not in self.touched:
            self.touched.append(frame)


async def fill(
    asked: PrivateFillRequest,
    *,
    chrome: UnloggedPage,
    url: str,
    target_id: str,
    held: HeldFills,
    mark_element: MarkField,
) -> PrivateFillReceipt:
    """Type each of `asked.fields` into its target on the page at `url`, recording each value
    typed in `held`, and press Enter in a single one-time code's field when asked to submit.
    WrongSite, nothing typed, when the page isn't on `asked.origin`; once it leaves, each field
    not filled yet is refused `left_site`."""
    origin = page_origin(url)
    if origin != asked.origin:
        raise WrongSite(
            f"The page in front is on {origin or 'no website'}, not {asked.origin}, so nothing "
            "was typed: open that site's page first."
        )
    with held.typing(target_id):
        receipts: list[FieldReceipt] = []
        kinds: list[str] = []
        first_frame: UnloggedPage = chrome
        first_split = 0
        submitted = False
        async with chrome.child_frames() as frames:
            session = _FillSession(chrome, frames, mark_element, [chrome], held, target_id)
            try:
                for field in asked.fields:
                    receipt, kind, frame, split_count = await _fill_field(field, session)
                    if not receipts:
                        first_frame = frame
                        first_split = split_count
                    receipts.append(receipt)
                    kinds.append(kind)
                    if receipt.status == "filled":
                        await _record_filled(held, target_id, frame, field, split_count)
                landed = receipts[0].status == "filled" and kinds[0] == "input"
                submitted = (
                    asked.submit_after_fill
                    and landed
                    and (
                        await _submit_split(first_frame, receipts[0].id, first_split - 1)
                        if first_split > 0
                        else await _submit(first_frame, receipts[0].id)
                    )
                )
            except LeftSite:
                receipts += [_refused(each, "left_site") for each in asked.fields[len(receipts) :]]
            finally:
                await _unmark_all(session.touched)
    return PrivateFillReceipt(fields=receipts, submitted=submitted)


async def preflight(
    asked: PrivatePreflightRequest, *, chrome: UnloggedPage, url: str, mark_element: MarkField
) -> PrivatePreflight:
    """Whether each of `asked.fields` can be found and typed in on the page at `url`, found as a
    fill finds it; nothing is typed. WrongSite when the page isn't, or stops being, on
    `asked.origin`."""
    origin = page_origin(url)
    if origin != asked.origin:
        raise WrongSite(
            f"The page in front is on {origin or 'no website'}, not {asked.origin}: open that "
            "site's page first."
        )
    checks: list[FieldCheck] = []
    async with chrome.child_frames() as frames:
        session = _FillSession(chrome, frames, mark_element, [chrome])
        try:
            for field in asked.fields:
                reason, kind, frame = await _located(field.id, field.target, field.kind, session)
                session.note_touched(frame)
                if reason is None:
                    checks.append(
                        FieldCheck(id=field.id, status="reachable", one_line=kind == "input")
                    )
                elif reason == "missing":
                    checks.append(FieldCheck(id=field.id, status="missing", detail=_MISSING))
                else:
                    checks.append(
                        FieldCheck(
                            id=field.id, status="refused", reason=reason, detail=_DETAILS[reason]
                        )
                    )
        except LeftSite:
            raise WrongSite(
                f"The page in front moved off {asked.origin} while its fields were checked: "
                "read it again."
            ) from None
        finally:
            await _unmark_all(session.touched)
    return PrivatePreflight(fields=checks)


async def _unmark_all(frames: Sequence[UnloggedPage]) -> None:
    with contextlib.suppress(Exception):
        async with asyncio.timeout(5):
            for frame in frames:
                with contextlib.suppress(Exception):
                    await frame.evaluate(UNMARK)


async def _try_locate_frame(
    frame: UnloggedPage, key: str, how: str, words: str, kind: FieldKind
) -> dict[str, object]:
    try:
        answer = await frame.evaluate(_LOCATE, key, how, words, kind)
    except LeftSite:
        raise
    except Exception:  # noqa: BLE001 - a frame that detached or errored doesn't block other frames
        return {"missing": True}
    return cast(dict[str, object], json.loads(answer or '{"missing": true}'))


async def _locate_in_frames(
    key: str, how: str, words: str, kind: FieldKind, session: _FillSession
) -> tuple[FillReason | Literal["missing"] | None, str, UnloggedPage]:
    for frame in session.frames:
        found = await _try_locate_frame(frame, key, how, words, kind)
        if found.get("missing"):
            continue
        if found.get("refused"):
            return cast(FillReason, found["refused"]), "", frame
        return None, str(found.get("kind", "")), frame
    unreachable = await session.chrome.holds_unreachable(how, words, session.frames)
    return unreachable or "missing", "", session.chrome


async def _located(
    key: str, target: FillTarget, kind: FieldKind, session: _FillSession
) -> tuple[FillReason | Literal["missing"] | None, str, UnloggedPage]:
    how, words = ("selector", target.selector) if target.selector else ("label", target.label or "")
    try:
        answer = (
            await session.mark_element(target.ref, key, kind)
            if target.ref is not None
            else await session.chrome.evaluate(_LOCATE, key, how, words, kind)
        )
    except ElementGone:
        answer = ""
    found = json.loads(answer or '{"missing": true}')
    if found.get("left_site"):
        raise LeftSite
    if not found.get("missing"):
        if found.get("refused"):
            return found["refused"], "", session.chrome
        return None, str(found.get("kind", "")), session.chrome
    if target.ref is not None:
        return "missing", "", session.chrome
    return await _locate_in_frames(key, how, words, kind, session)


async def _fill_field(
    field: PrivateField, session: _FillSession
) -> tuple[FieldReceipt, str, UnloggedPage, int]:
    reason, kind, frame = await _located(field.id, field.target, field.kind, session)
    session.note_touched(frame)
    if reason == "missing":
        return FieldReceipt(id=field.id, status="missing", detail=_MISSING), "", frame, 0
    if reason is not None:
        return _refused(field, reason), "", frame, 0
    value = field.value.get_secret_value()
    if kind == "input" and ("\n" in value or "\r" in value):
        return _refused(field, "one_line"), kind, frame, 0
    await frame.evaluate(_PROTECT, field.id)
    await frame.evaluate(_BEFORE)
    assert session.held is not None
    held = session.held
    try:
        taken, split_count = await _type_field(
            frame,
            field,
            value,
            may_type=lambda: held.filled(
                session.target_id, None, field.value, secret=field.kind in SECRET_KINDS
            ),
        )
    except Unfit as unfit:
        return _refused(field, unfit.reason), kind, frame, 0
    if not taken:
        await frame.evaluate(_UNDO, field.id)
        return _refused(field, "not_taken"), kind, frame, 0
    return FieldReceipt(id=field.id, status="filled"), kind, frame, split_count


async def _type_field(
    frame: UnloggedPage,
    field: PrivateField,
    value: str,
    *,
    may_type: Callable[[], None],
) -> tuple[bool, int]:
    if field.kind == "otp":
        chars = _split_chars(value)
        if len(chars) >= 2:
            prepared = int(await frame.evaluate(_PREPARE_SPLIT, field.id, str(len(chars))) or 0)
            if prepared == len(chars):
                return await _type_split(
                    frame, field.id, chars, field.kind, may_type=may_type
                ), prepared
    return await type_in(frame, _typing(field.id, value, field.kind), may_type=may_type), 0


async def _type_split(
    chrome: UnloggedPage,
    key: str,
    chars: str,
    kind: FieldKind,
    *,
    may_type: Callable[[], None],
) -> bool:
    for index, char in enumerate(chars):
        focused = await chrome.evaluate(_FOCUS_SPLIT, key, str(index), kind)
        if focused in _UNFIT:
            raise Unfit(cast(FillReason, focused))
        if index == 0:
            may_type()
        if focused != "yes":
            return False
        await asyncio.sleep(_SPLIT_STEP_DELAY)
        typed = await chrome.evaluate(_KEY_SPLIT, key, str(index), char, kind)
        if typed in _UNFIT:
            raise Unfit(cast(FillReason, typed))
        if typed != "yes":
            return False
    return await chrome.evaluate(_HOLDS_SPLIT, key, str(len(chars)), chars) == "yes"


async def _record_filled(
    held: HeldFills,
    target_id: str,
    frame: UnloggedPage,
    field: PrivateField,
    split_count: int,
) -> None:
    secret = field.kind in SECRET_KINDS
    if split_count > 0:
        for index in range(split_count):
            held.filled(
                target_id,
                await frame.backend_node(field.id, split_index=index),
                field.value,
                secret=secret,
                element_target=frame.target_id,
            )
        return
    held.filled(
        target_id,
        await frame.backend_node(field.id),
        field.value,
        secret=secret,
        element_target=frame.target_id,
    )


async def _submit(chrome: UnloggedPage, key: str) -> bool:
    if await chrome.evaluate(FOCUS, key, "select") != "yes":
        return False
    await chrome.press_enter()
    return True


async def _submit_split(chrome: UnloggedPage, key: str, last_index: int) -> bool:
    if await chrome.evaluate(_FOCUS_SPLIT, key, str(last_index), "") == "yes":
        await chrome.press_enter()
        return True
    return await _submit(chrome, key)


def _split_chars(value: str) -> str:
    if re.fullmatch(r"[\d\s-]*\d[\d\s-]*", value):
        return re.sub(r"\D", "", value)
    return value


def _typing(key: str, value: str, kind: FieldKind) -> Typing:
    if re.fullmatch(r"[\d\s-]*\d[\d\s-]*", value):
        return Typing(key, value, "digits", (re.sub(r"\D", "", value),), kind)
    return Typing(key, value, "exact", (value,), kind)


def _refused(field: PrivateField, reason: FillReason) -> FieldReceipt:
    return FieldReceipt(id=field.id, status="refused", reason=reason, detail=_DETAILS[reason])
