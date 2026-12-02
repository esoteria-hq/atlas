"""After input, wait until the page in front is quiet, and say what the input changed.

A probe in its own isolated world (`atlas-page-probe`), which the page's scripts cannot see,
counts changes in the page and its same-site frames and names its document. One look before an
action and the look that ends its settling give the action's `PageChange`. Settling ends once
the document is parsed, nothing in it changed for `QUIET` seconds since the input, and the tab
has no fresh request or download of this action in flight; at most `IN_PAGE` seconds past the
input or a new document's parse, and `NEW_PAGE` while a new document is still on its way, as
browser-use waits. It never raises (but on cancellation) and never
fails the action: a page that won't settle is read as it stands.

The probe and the settling rule are adapted from browser-use 1.0.5's `ax.py` (MIT,
`THIRD_PARTY_NOTICES.md`).
"""

import asyncio
import contextlib
import json
import time
from collections.abc import Callable, Generator
from contextvars import ContextVar
from dataclasses import dataclass

from cloud_computer.browser_startup import ReadySession
from cloud_computer.contracts import PageChange

QUIET = 0.08
IN_PAGE = 0.8
NEW_PAGE = 3.0
# Requests older than this are long polls, streams or analytics, not the action's.
FRESH_REQUEST = 1.5
_LOOK_SECONDS = 2.0
_WORLD = "atlas-page-probe"

# The probe keeps its state in its own world's `window`. An attribute rewritten with the value
# it had changes nothing, and a style write counts only as the first on its element in 200 ms,
# so an animation goes quiet while a menu shown by style.display is a change. A same-site frame
# the probe hasn't seen (a frame navigated) is a change too; other sites' frames can't be seen.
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
    """The page in front as the probe saw it: its tab, address and document, how many changes
    the probe has counted in it and how long ago the last was, and whether it is parsed."""

    target: str
    url: str
    document: str
    changes: int
    idle: float
    parsed: bool


@dataclass(frozen=True)
class Traffic:
    """The tab's requests as its observer last heard them: how many are in flight that started
    under `FRESH_REQUEST` seconds ago, seconds since one last started or ended, and whether a
    request for a new top document is still in flight."""

    fresh: int
    quiet_for: float
    opening: bool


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
    """One action's settling: the look before it, when its input ended, and the look and traffic
    its settling ended on."""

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
        """Whether requests or a download still hold the page, and whether a new top document
        is on its way."""
        traffic = self.signals.traffic()
        opening = bool(traffic and traffic.opening)
        held = bool(traffic and (traffic.fresh or traffic.quiet_for < QUIET or opening))
        return held or self.signals.downloading(), opening

    async def _wait(self, until: Callable[[], bool]) -> Look | None:
        start = time.monotonic()
        since = self.input_ended if self.input_ended is not None else start
        # Half of what is left stays for reading the page, as the privacy check leaves it.
        longest = start + max(self.deadline - start, 0) / 2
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
        """When settling gives up: `IN_PAGE` after the input on the same document or after a
        new document's parse (a page that keeps animating is read then), `NEW_PAGE` while one is
        on its way or between documents, and never past `longest`, however long a new document
        takes to parse."""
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
    one."""
    operation = _OPERATION.get()
    if operation is not None:
        await operation.settle(until)
