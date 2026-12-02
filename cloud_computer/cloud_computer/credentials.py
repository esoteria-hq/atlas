"""Credential-surface checks return only a flag, including frames and shadow roots.

Payment card fields (number, expiry, security code) are credential surfaces too: Atlas never types
in them itself, and nothing reads a page while they hold a value
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md).
A check that admits the private fill's own fields (`admit_own_fills`, for text reads and actions)
lets a page through whose only filled protected fields are ones the service typed itself
(`held_fills`, by element); their values are taken out of every answer. While a page may still
show a secret a fill typed (in its address after a form sent by GET, its text, another field), it
reads with the secret hidden and every stricter check (a picture) refuses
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
from cloud_computer.credential_fields import CONTROLS, IDENTITY, NON_INPUT

if TYPE_CHECKING:
    from browser_use.actor.page import Page as TargetPage
    from cdp_use import CDPClient
    from cdp_use.cdp.page.types import FrameTree

# Called with the elements the private fill typed in (`own`): a filled one of them only notes
# `ownFilled`, unless the check is for empty fields too.
_SCAN = (
    (
        "(...own) => {\n let ownFilled = false;\n"
        + IDENTITY
        + """
 function check(root, frames, empty) {
   for (const node of root.querySelectorAll('*')) {
     if (node.shadowRoot && check(node.shadowRoot, frames, empty)) return true;
     if (frames === 'readable' && node.tagName === 'IFRAME') {
       // Only the frames the page can read; another site's is the frame inspection's to check.
       let inner = null;
       try { inner = node.contentDocument; } catch (_) {}
       if (inner && check(inner, frames, empty)) return true;
     } else if (frames && node.tagName === 'IFRAME') {
       try {
         // A pending frame may still expose its initial document before its src commits.
         const source = new URL(node.src || 'about:blank', node.ownerDocument.baseURI);
         const inherited = source.protocol === 'about:' &&
           (source.pathname === 'blank' || source.pathname === 'srcdoc');
         // Accessible inherited documents share the checked top document's origin even
         // when their own URL is about:srcdoc. Window.origin can be shadowed by page scripts.
         if (!node.hasAttribute('srcdoc') && !inherited &&
             (source.origin === 'null' || source.origin !== document.location.origin))
           return true;
         if (node.hasAttribute('sandbox') && !node.sandbox.contains('allow-same-origin'))
           return true;
         if (!node.contentDocument || check(node.contentDocument, frames, empty)) return true;
       } catch (_) { return true; }
     }
     if (!node.matches('__CONTROLS__')) continue;
     if (node.matches('__NON_INPUT__') && !node.hasAttribute('data-secret')) continue;
     if (protectedField(node) && (empty
       ? (node.getClientRects().length || String(node.value || '').length)
       : String(node.value || node.textContent || '').length)) {
       if (!empty && own.includes(node)) { ownFilled = true; continue; }
       return true;
     }
   }
   return false;
 }
"""
    )
    .replace("__CONTROLS__", CONTROLS)
    .replace("__NON_INPUT__", NON_INPUT)
)


CHECK = _SCAN + " return check(document, true, false) ? 'yes' : 'no'; }"

# Whether any of `values` is still in the page: its address, markup, text or any field, in it and
# the frames and open shadow roots it can read; run in an isolated world, out of the page's sight.
# A value of fewer than four characters counts only as a field's or an address parameter's whole
# value, as it is in any page's markup; digits count however a page groups them.
_SHOWS = r"""(values) => {
  const documents = [document];
  for (let i = 0; i < documents.length && documents.length < 64; i++)
    for (const frame of documents[i].querySelectorAll('iframe, frame')) {
      try { if (frame.contentDocument) documents.push(frame.contentDocument); } catch (_) {}
    }
  const texts = [], whole = [];
  for (const inside of documents) {
    texts.push(inside.location.href);
    for (const [, each] of new URL(inside.location.href).searchParams) whole.push(each.trim());
    const roots = [inside];
    for (let i = 0; i < roots.length; i++) {
      const root = roots[i];
      const top = root === inside ? inside.documentElement : root;
      if (top) texts.push(top.textContent || '', root === inside ? top.outerHTML : top.innerHTML);
      for (const node of root.querySelectorAll('*'))
        if (node.shadowRoot) roots.push(node.shadowRoot);
      for (const field of root.querySelectorAll('input, textarea')) {
        texts.push(field.value);
        whole.push(field.value.trim());
      }
    }
  }
  const all = texts.join('\n');
  return values.some((value) => {
    if (whole.includes(value.trim())) return true;
    if (value.length < 4) return false;
    const coded = encodeURIComponent(value);
    if ([value, coded, coded.replace(/%20/g, '+')].some((form) => all.includes(form))) return true;
    const digits = /^[\d\s-]+$/.test(value) ? value.replace(/\D/g, '') : '';
    return digits.length >= 4
      && new RegExp('(?<!\\d)' + [...digits].join('[\\s\\u00a0-]?') + '(?!\\d)').test(all);
  }) ? 'yes' : 'no';
}"""
# A document still being parsed may hold fields the parser hasn't reached; a parsed one whose
# images or frames are still loading (a heavy page's load may never finish) has them all, and
# its frames are checked on their own.
FRAME_CHECK = (
    _SCAN + " if (check(document, false, false)) return 'yes'; "
    "if (document.readyState === 'loading') return 'loading'; return ownFilled ? 'own' : 'no'; }"
)
# Visible sign-in or payment fields in the page and the frames it can read: what makes a page
# one to take over rather than work from a screenshot.
SIGN_IN_SHOWN = _SCAN + " return check(document, 'readable', true) ? 'yes' : 'no'; }"


SENSITIVE_ELEMENT = "function() {\n" + IDENTITY + " return protectedField(this) ? 'yes' : 'no'; }"


FOCUSED = (
    """() => {
 let element = document.activeElement;
 while (element) {
   if (element.shadowRoot && element.shadowRoot.activeElement) {
     element = element.shadowRoot.activeElement; continue;
   }
   if (element.tagName === 'IFRAME') {
     try { element = element.contentDocument.activeElement; continue; }
     catch (_) { return 'yes'; }
   }
   break;
 }
 return ("""
    + SENSITIVE_ELEMENT
    + """).call(element);
}"""
)


# When the browser action under way must be done by (loop time), set by `within`: a privacy
# check inside it retries a changing page for at most half of what is left.
_DEADLINE: ContextVar[float | None] = ContextVar("browser_action_deadline", default=None)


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
            # A page whose frames keep changing is retried for half the time there is: half the
            # caller's, or of what is left of the action it is part of, so the action itself
            # and its other check still fit and the page is refused in words, not a timeout.
            now = asyncio.get_running_loop().time()
            stop = now + give_up_after / 2
            if (deadline := _DEADLINE.get()) is not None:
                stop = min(stop, now + max(deadline - now, 0) / 2)
            own = held.owned(target_id) if held and admit_own_fills else frozenset[int]()
            own_seen = await _inspect_frames(page, strict_shadow=strict_shadow, stop=stop, own=own)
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
        # No protected field on the page holds a value, so neither does one a private fill typed,
        # and nothing else on it shows a secret one did.
        held.cleared(target_id)
    elif not admit_own_fills:
        raise RepTookOver(
            "This page may still show a secret Atlas filled privately (in its address, its text or "
            "another field), so no picture or other capture is made of it. Read it with "
            "ReadPageElements, where it reads hidden, or open another page."
        )


async def _shows(page: TargetPage, values: list[str]) -> bool:
    """Whether the page still shows any of `values` (`_SHOWS`); True when it can't be told."""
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


async def _inspect_frames(
    page: TargetPage, *, strict_shadow: bool, stop: float, own: frozenset[int]
) -> bool:
    """Whether a field the private fill typed in (`own`) still holds its value."""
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
            # Loading widgets and ad frames replace their Chrome frame/context mid-check, on a
            # busy page again and again: a page that changed is retried until `stop`, any other
            # failure four times. A retry repeats the entire audit; no content is released
            # from a partial inspection.
            attempt += 1
            pause = min(0.5 * attempt, 1.5)
            changed = isinstance(error, _PageChanged)
            if (not changed and attempt == 4) or asyncio.get_running_loop().time() + pause >= stop:
                raise
            await asyncio.sleep(pause)


_OWN_GROUP = "atlas-own-fills"


class _ProtectedInput(Exception):
    """Filled sensitive input prevents all model capture."""


class _UncheckedSurface(Exception):
    """Only a fixed, value-free description of the surface may cross the privacy boundary."""


class _PageChanged(Exception):
    """Frame navigation invalidated the privacy check; retry against the new document."""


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
        self.frame_count = 0
        self.strict_shadow = strict_shadow
        self.shadow_sessions: set[str] = set()
        # The private fill's own fields, by backend node: a node's number means that element only
        # on the page's own session (another site's frame is another process, and numbers its own).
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
        self.frame_count += len(frames)
        if self.frame_count > 64:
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
        """The private fill's own elements as objects of `context`, those that are still there."""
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
        # Execution-context IDs are local to the target. A remote frame's ID may collide with
        # a parent context, so it must be inspected on its own session even if world creation works.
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
    """A pierced document's closed shadow roots (backend IDs) and embedded frames, in one walk:
    the audit reads both twice per document, and on a large page (Wikipedia's ~3 MB tree) the
    separate walks cost more than Chrome took to send it (measured 2026-11-16)."""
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
