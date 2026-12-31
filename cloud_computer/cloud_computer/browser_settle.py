"""After input, wait until the page in front is quiet, and say what the input changed.

The probe and the settling rule are adapted from browser-use 1.0.5's `ax.py` (MIT,
`THIRD_PARTY_NOTICES.md`).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import Callable, Generator
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from cloud_computer.contracts import PageChange
from cloud_computer.credentials import ONE_WAIT_SHARE_OF_TIME_LEFT

if TYPE_CHECKING:
    from cloud_computer.browser_startup import ReadySession

QUIET = 0.08
IN_PAGE = 0.8
NEW_PAGE = 3.0
# Requests older than this are long polls, streams or analytics, not the action's.
FRESH_REQUEST = 1.5
_LOOK_SECONDS = 2.0
_WORLD = "atlas-page-probe"
_STAY_OPEN_OR_UNANSWERED = {"WebSocket", "EventSource", "Media", "Ping", "CSPViolationReport"}
_CHANGE_ONLY_LOOKS = {"Image", "Font", "TextTrack"}
_NOT_FOR_THIS_PAGE_NOW = {"Prefetch", "Manifest"}
_SETTLING_IGNORES = _STAY_OPEN_OR_UNANSWERED | _CHANGE_ONLY_LOOKS | _NOT_FOR_THIS_PAGE_NOW

PROBE = r"""(() => {
  let state = window.__atlasProbe;
  const first = !state;
  if (first) {
    state = window.__atlasProbe = {
      changes: 0, last: performance.now(), document: String(Math.random()), watched: new WeakSet(),
    };
  }
  const changed = () => { state.changes++; state.last = performance.now(); };
  const watch = (win, counted) => {
    const doc = win.document;
    if (state.watched.has(doc)) return;
    state.watched.add(doc);
    if (counted) changed();
    const styled = new WeakMap();
    new MutationObserver((records) => {
      try {
        const now = performance.now();
        let real = false;
        for (const r of records) {
          const name = r.attributeName;
          if (name && r.oldValue === r.target.getAttributeNS(r.attributeNamespace, name)) continue;
          if (r.attributeName !== 'style') real = true;
          else if (now - (styled.get(r.target) ?? -1e9) > 200) real = true;
          if (r.attributeName === 'style') styled.set(r.target, now);
        }
        if (real) changed();
      } catch (_) { changed(); }
    }).observe(doc, {subtree: true, childList: true, attributes: true, attributeOldValue: true,
                     characterData: true});
    for (const type of ['input', 'change', 'scroll'])
      win.addEventListener(type, changed, {capture: true, passive: true});
  };
  const frames = (win) => {
    for (let i = 0; i < win.frames.length; i++) {
      let inner;
      try {
        inner = win.frames[i];
        if (!inner.document) continue;
      } catch (_) {
        continue;
      }
      watch(inner, !first);
      frames(inner);
    }
  };
  watch(window, false);
  frames(window);
  return JSON.stringify({
    url: location.href, document: state.document, changes: state.changes,
    idle: (performance.now() - state.last) / 1000, parsed: document.readyState !== 'loading',
  });
})()"""


@dataclass(frozen=True)
class Look:
    """The page in front as the probe saw it."""

    target: str
    url: str
    document: str
    changes: int
    idle: float
    parsed: bool


@dataclass(frozen=True)
class Traffic:
    """The tab's requests as its observer last heard them; `fresh` counts those started under
    `FRESH_REQUEST` seconds ago."""

    fresh: int
    quiet_for: float
    opening: bool


class _Requests:
    def __init__(self) -> None:
        self._open: dict[tuple[str, str], tuple[float, bool]] = {}
        self._last = 0.0

    def started(self, session_id: str, request: str, *, document: bool) -> None:
        now = time.monotonic()
        if len(self._open) >= 500:
            self._open = {key: row for key, row in self._open.items() if now - row[0] < 30}
        if len(self._open) < 500:
            self._open[(session_id, request)] = (now, document)
        self._last = now

    def ended(self, session_id: str, request: str) -> None:
        if self._open.pop((session_id, request), None) is not None:
            self._last = time.monotonic()

    def detach_session(self, session_id: str) -> bool:
        dropped = [key for key in self._open if key[0] == session_id]
        for key in dropped:
            del self._open[key]
        if dropped:
            self._last = time.monotonic()
        return bool(dropped)

    def empty(self) -> bool:
        return not self._open

    def traffic(self) -> Traffic:
        now = time.monotonic()
        return Traffic(
            fresh=sum(now - started < FRESH_REQUEST for started, _ in self._open.values()),
            quiet_for=now - self._last,
            opening=any(document for _, document in self._open.values()),
        )


def _no_epoch() -> int:
    return 0


def _always_allowed() -> bool:
    return True


class TabTraffic:
    """Per-tab in-flight requests observed directly on the driver's Chrome connection."""

    def __init__(self) -> None:
        self._by_target: dict[str, _Requests] = {}
        self._session_targets: dict[str, str] = {}
        self._epoch: Callable[[], int] = _no_epoch
        self._allowed: Callable[[], bool] = _always_allowed
        self._seen_epoch: int | None = None

    def bind(self, epoch: Callable[[], int], allowed: Callable[[], bool]) -> None:
        self._epoch = epoch
        self._allowed = allowed
        self.clear()

    def clear(self) -> None:
        self._seen_epoch = None
        self._by_target.clear()
        self._session_targets.clear()

    def _sync_epoch(self) -> None:
        epoch = self._epoch()
        if self._seen_epoch != epoch:
            self._by_target.clear()
            self._seen_epoch = epoch

    def observe(
        self,
        method: str,
        params: dict[str, Any],
        session_id: str | None,
        fallback: Callable[[str], str | None],
    ) -> None:
        if method == "Target.attachedToTarget":
            self._attached(params)
        elif method == "Target.detachedFromTarget":
            self._detached(params, fallback)
        elif session_id is not None and method in {
            "Network.requestWillBeSent",
            "Network.loadingFinished",
            "Network.loadingFailed",
        }:
            if not self._allowed():
                self._by_target.clear()
                self._seen_epoch = None
                return
            self._sync_epoch()
            self._network(method, params, session_id, fallback)

    def _attached(self, params: dict[str, Any]) -> None:
        attached = params.get("sessionId")
        info = params.get("targetInfo")
        if isinstance(attached, str) and isinstance(info, dict):
            target_id = cast(dict[str, Any], info).get("targetId")
            if isinstance(target_id, str):
                self._session_targets[attached] = target_id

    def _detached(self, params: dict[str, Any], fallback: Callable[[str], str | None]) -> None:
        detached = params.get("sessionId")
        if not isinstance(detached, str):
            return
        raw_target = params.get("targetId")
        target_id = self._session_targets.pop(detached, None) or (
            raw_target if isinstance(raw_target, str) and raw_target else fallback(detached)
        )
        if target_id is None:
            for requests in self._by_target.values():
                if requests.detach_session(detached):
                    break
            return
        requests = self._by_target.get(target_id)
        if requests is not None:
            requests.detach_session(detached)
        if (
            requests is None or requests.empty()
        ) and target_id not in self._session_targets.values():
            self._by_target.pop(target_id, None)

    def _network(
        self,
        method: str,
        params: dict[str, Any],
        session_id: str,
        fallback: Callable[[str], str | None],
    ) -> None:
        target_id = self._session_targets.get(session_id) or fallback(session_id)
        request_id = params.get("requestId")
        if target_id is None or not isinstance(request_id, str):
            return
        self._session_targets[session_id] = target_id
        if method == "Network.requestWillBeSent":
            raw_kind = params.get("type", "Other")
            kind = raw_kind if isinstance(raw_kind, str) else "Other"
            if kind not in _SETTLING_IGNORES:
                document = kind == "Document" and params.get("frameId") == target_id
                self._by_target.setdefault(target_id, _Requests()).started(
                    session_id, request_id, document=document
                )
        elif (requests := self._by_target.get(target_id)) is not None:
            requests.ended(session_id, request_id)

    def traffic(self, target_id: str | None) -> Traffic | None:
        if target_id is None:
            return None
        if not self._allowed():
            self._by_target.clear()
            self._seen_epoch = None
            return None
        self._sync_epoch()
        requests = self._by_target.get(target_id)
        if requests is None:
            return Traffic(fresh=0, quiet_for=time.monotonic(), opening=False)
        return requests.traffic()


@dataclass(frozen=True)
class Signals:
    """What else holds settling: the tab's traffic (None while unobserved) and whether a download
    that began during the action is still arriving."""

    traffic: Callable[[], Traffic | None] = lambda: None
    downloading: Callable[[], bool] = lambda: False


async def look(session: ReadySession) -> Look | None:
    """The probe's answer for the page in front; None when it can't answer (a document between
    navigations, a tab gone)."""
    try:
        async with asyncio.timeout(_LOOK_SECONDS):
            cdp = await session.get_or_create_cdp_session(focus=False)
            send, on = cdp.cdp_client.send, cdp.session_id
            # A tab's main frame has the tab's own id.
            world = await send.Page.createIsolatedWorld(
                params={"frameId": cdp.target_id, "worldName": _WORLD}, session_id=on
            )
            answer = await send.Runtime.evaluate(
                params={
                    "expression": PROBE,
                    "contextId": world["executionContextId"],
                    "returnByValue": True,
                },
                session_id=on,
            )
        seen = json.loads(str(answer["result"].get("value")))
        return Look(
            target=cdp.target_id,
            url=str(seen["url"]),
            document=str(seen["document"]),
            changes=int(seen["changes"]),
            idle=float(seen["idle"]),
            parsed=bool(seen["parsed"]),
        )
    except Exception:  # noqa: BLE001 - a page between documents fails in many ways; each means "no look now"
        return None


def change_between(before: Look | None, after: Look | None, *, opening: bool) -> PageChange | None:
    """What the action did, from the look before it and the one that ended its settling."""
    if opening and (after is None or before is None or after.document == before.document):
        return "loading"
    if before is None or after is None:
        return None
    if (after.target, after.document, after.url) != (before.target, before.document, before.url):
        return "navigated"
    return "changed" if after.changes != before.changes else "none"


@dataclass
class Operation:
    """One action's settling."""

    session: ReadySession
    signals: Signals
    deadline: float
    before: Look | None = None
    input_ended: float | None = None
    after: Look | None = None
    opening: bool = False
    _settled: bool = False

    async def settle(self, until: Callable[[], bool] = lambda: False) -> None:
        """Wait until the page in front is quiet after the input, or `until` holds. Settling
        again with no input in between returns at its first look, unless the page changed
        meanwhile."""
        if self.input_ended is None:
            self.input_ended = time.monotonic()
        self.after = await self._wait(until)
        traffic = self.signals.traffic()
        self.opening = bool(traffic and traffic.opening)
        self._settled = True

    def change(self) -> PageChange | None:
        return (
            change_between(self.before, self.after, opening=self.opening) if self._settled else None
        )

    def _busy(self) -> tuple[bool, bool]:
        traffic = self.signals.traffic()
        opening = bool(traffic and traffic.opening)
        held = bool(traffic and (traffic.fresh or traffic.quiet_for < QUIET or opening))
        return held or self.signals.downloading(), opening

    async def _wait(self, until: Callable[[], bool]) -> Look | None:
        start = time.monotonic()
        since = self.input_ended if self.input_ended is not None else start
        longest = start + max(self.deadline - start, 0) * ONE_WAIT_SHARE_OF_TIME_LEFT
        parsed: tuple[str, float] | None = None
        seen: Look | None = None
        while True:
            if until():
                return seen
            current = await look(self.session)
            busy, opening = self._busy()
            now = time.monotonic()
            seen = current or seen
            if (
                current is not None
                and current.parsed
                and (parsed is None or parsed[0] != current.document)
            ):
                parsed = (current.document, now)
            end = self._end(start, current, parsed, opening, longest)
            if current is not None and current.parsed:
                idle = min(current.idle, now - since)
                if idle >= QUIET and not busy:
                    return current
                pause = max(QUIET - idle, 0.02)
            else:
                pause = 0.04
            if now + pause >= end:
                return seen
            await asyncio.sleep(pause)

    def _end(
        self,
        start: float,
        current: Look | None,
        parsed: tuple[str, float] | None,
        opening: bool,
        longest: float,
    ) -> float:
        before = self.before
        if opening or (current is None and before is not None):
            return min(start + NEW_PAGE, longest)
        if current is None or (
            before and (current.target, current.document) == (before.target, before.document)
        ):
            return min(start + IN_PAGE, longest)
        if parsed is not None and parsed[0] == current.document:
            return min(parsed[1] + IN_PAGE, longest)
        return longest


_OPERATION: ContextVar[Operation | None] = ContextVar("browser_operation", default=None)


@contextlib.contextmanager
def operating(operation: Operation) -> Generator[None]:
    """`operation` is the action running in this task, for `settled` to find."""
    token = _OPERATION.set(operation)
    try:
        yield
    finally:
        _OPERATION.reset(token)


async def settled(until: Callable[[], bool] = lambda: False) -> None:
    """Wait for the page to settle after the input just sent, or until `until` holds, inside the
    running action (before its new-tab watch looks for what the input opened); nothing outside
    one. Never raises but on cancellation; a page that won't settle is read as it stands."""
    operation = _OPERATION.get()
    if operation is not None:
        await operation.settle(until)
