"""Private fill: type values the engine holds in memory into a page's fields, answering only a
receipt per field.

This is the one path a private value takes into a page: a saved password, a code the user typed into
a Secure Form, a one-time card (`checkout.py` types its card through `type_in`). The value goes to
Chrome over its protocol directly (browser-use's own calls log their arguments), with the protocol's
logging dropped meanwhile (`held_fills`), and only inside the site-checked script that focuses its
field and types it there, never as input sent to whatever holds the focus, which another site's
frame can take. A field is found in the page, its open shadow roots and
its same-origin frames; a field behind a closed shadow root or in another site's frame is refused,
nothing typed, and so is one that doesn't fit the value's kind: a password goes only into a password
field, and no other secret into a search box or a text area. Every step checks the page is still on
the fill's site, so a page that loads another site's document part-way gets nothing more. A filled
field is marked `data-secret`, so a picture, and every read and action on a page where any other
field holds a value, refuses while it holds the value, until the page submits or leaves; the value
stays in it for the site to receive. The service records each field it filled by tab and element
(`held_fills`), so the page can still be read with the values hidden and its own sign-in button
clicked. Nothing is clicked or submitted here, except Enter in a single one-time code's one-line
field the request asked to submit, once the code landed. A Secure Form's preflight (`preflight`)
finds and checks every target the same way before the user is asked, and types nothing
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md,
docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md).
"""

import asyncio
import contextlib
import json
import re
from collections.abc import Awaitable, Callable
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


class WrongSite(BrowserRefusal):
    status = 409


class LeftSite(Exception):
    """The page in front is no longer on the fill's site: another document loaded since."""


# The object group and isolated world a fill's searches use.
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

# The functions every fill script starts with: `roots`, every document and open shadow root
# reachable from the page, same-origin frames included; `marked`, the field a fill marked
# `data-atlas-fill="<key>"` in any of them; `setValue`, a value set as a script sets it;
# `unfit`, why a field can't hold a value of the fill's `kind` ("" when it can, or no kind given);
# and `everyField`, every input and text area in all of them.
FIELD_HELPERS = """function roots(root, found) {
  found.push(root);
  for (const node of root.querySelectorAll('*')) {
    if (node.shadowRoot) roots(node.shadowRoot, found);
    if (node.tagName === 'IFRAME') {
      try { if (node.contentDocument) roots(node.contentDocument, found); } catch (_) {}
    }
  }
  return found;
}
function marked(key) {
  for (const root of roots(document, [])) {
    const field = root.querySelector(`[data-atlas-fill="${CSS.escape(key)}"]`);
    if (field) return field;
  }
  return null;
}
function setValue(field, value) {
  const prototype = field.tagName === 'SELECT' ? HTMLSelectElement.prototype
    : field.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(prototype, 'value').set.call(field, value);
  field.dispatchEvent(new Event('input', {bubbles: true}));
  field.dispatchEvent(new Event('change', {bubbles: true}));
}
function unfit(field, kind) {
  if (kind === 'password')
    return field.tagName === 'INPUT' && field.type === 'password' ? '' : 'not_a_password_field';
  const secret = ['otp', 'card_number', 'security_code', 'other_secret'].includes(kind);
  const shown = field.tagName === 'TEXTAREA' || field.type === 'search'
    || field.getAttribute('role') === 'searchbox';
  return secret && shown ? 'not_for_secrets' : '';
}
function everyField() {
  return roots(document, []).flatMap((root) => [...root.querySelectorAll('input, textarea')]);
}
"""

# Whether `field` can take a typed value of the fill's `kind`, and marks it with `key` if so:
# {"kind": "input" or "textarea"}, or {"refused": why}.
_MARK = """function mark(field, key, kind) {
  for (let node = field; ;) {
    const root = node.getRootNode();
    if (!(root instanceof ShadowRoot)) break;
    if (root.mode === 'closed') return {refused: 'closed_shadow_root'};
    node = root.host;
  }
  // A frame's script reaches the top document only when the two are from the same site.
  try { if (!window.top.document) return {refused: 'other_site_frame'}; }
  catch (_) { return {refused: 'other_site_frame'}; }
  const skip = /^(hidden|submit|button|checkbox|radio|image|reset|file|range|color)$/i;
  const element = field.tagName === 'TEXTAREA' ? 'textarea'
    : field.tagName === 'INPUT' && !skip.test(field.type) ? 'input' : '';
  if (!element || field.disabled || field.readOnly) return {refused: 'not_a_field'};
  const why = unfit(field, kind || '');
  if (why) return {refused: why};
  field.setAttribute('data-atlas-fill', key);
  return {kind: element};
}
"""

# The first field in `root`, its open shadow roots and same-origin frames that a CSS selector
# (`how` "selector") or the words of its label (`how` "label") name, or null.
_FIND = """function find(root, how, target) {
  const words = (text) => String(text || '').toLowerCase().replace(/[\\s:*]+/g, ' ').trim();
  const names = (node) => [
    ...[...(node.labels || [])].map((label) => label.textContent),
    node.getAttribute('aria-label'), node.getAttribute('placeholder'),
    ...String(node.getAttribute('aria-labelledby') || '').split(/\\s+/).filter(Boolean)
      .map((id) => node.getRootNode().getElementById?.(id)?.textContent),
  ].map(words);
  for (const each of roots(root, [])) {
    let field = null;
    if (how === 'selector') {
      try { field = each.querySelector(target); } catch (_) { return null; }
    } else {
      field = [...each.querySelectorAll('input, textarea')].find((node) =>
        node.getClientRects().length && names(node).includes(words(target)));
    }
    if (field) return field;
  }
  return null;
}
"""

# Finds the field a selector or label names and marks it (`mark`); {"missing": true} if the page
# has none where a script of it can reach.
_LOCATE = (
    "(key, how, target, kind) => {"
    + FIELD_HELPERS
    + _MARK
    + _FIND
    + """
  for (const root of roots(document, []))
    for (const old of root.querySelectorAll(`[data-atlas-fill="${CSS.escape(key)}"]`))
      old.removeAttribute('data-atlas-fill');
  const field = find(document, how, target);
  return JSON.stringify(field ? mark(field, key, kind) : {missing: true});
}"""
)

# Whether a frame's document (`_IN_FRAME`) or a closed shadow root (`_IN_ROOT`, called on it) has
# the field; the page's own scripts can reach neither, so the fill can't type there.
_IN_FRAME = (
    "(how, target) => {"
    + FIELD_HELPERS
    + _FIND
    + " return find(document, how, target) ? 'yes' : 'no'; }"
)
_IN_ROOT = (
    "function(how, target) {"
    + FIELD_HELPERS
    + _FIND
    + " return find(this, how, target) ? 'yes' : 'no'; }"
)

# The same for a snapshot's numbered element, called on it (`this`); {"left_site": true} when the
# top page is no longer on `origin` (a frame of another site's `mark` refuses itself).
MARK_ELEMENT = (
    "function(key, kind, origin) {"
    + FIELD_HELPERS
    + _MARK
    + """
  try {
    if (origin && window.top.location.origin !== origin) return JSON.stringify({left_site: true});
  } catch (_) {}
  return JSON.stringify(mark(this, key, kind));
}"""
)

# Marks the field `key` as holding a secret, so the privacy checks protect it while it is filled.
_PROTECT = (
    "(key) => {"
    + FIELD_HELPERS
    + """
  const field = marked(key);
  if (!field) return 'no';
  field.setAttribute('data-secret', '');
  return 'yes';
}"""
)

# The field `key` itself, for its backend node.
_MARKED = "(key) => {" + FIELD_HELPERS + " return marked(key); }"

# Where the page keeps what each field held just before a value was typed (`_BEFORE`), so a
# value a field wouldn't take can be taken out of every field it spread to (`_UNDO`).
_STASH = "window[Symbol.for('atlas-private-fill')]"
_BEFORE = (
    "() => {"
    + FIELD_HELPERS
    + f" {_STASH} = new Map(everyField().map((field) => [field, field.value])); }}"
)

# Empties the field `key`, and puts back what each other field held before the value was typed:
# a field that wouldn't take a value may hold part of it, and the page may have spread the rest
# (a code widget with a box per digit) or copied it elsewhere.
_UNDO = (
    "(key) => {"
    + FIELD_HELPERS
    + f" const before = {_STASH} || new Map();"
    + """
  const field = marked(key);
  if (field) setValue(field, '');
  for (const other of everyField()) {
    const was = before.has(other) ? before.get(other) : '';
    if (other !== field && other.value !== was) setValue(other, was);
  }
}"""
)

# Forgets which fields a fill marked, and what they held before; the fields keep their values and
# `data-secret`.
UNMARK = (
    "() => {"
    + FIELD_HELPERS
    + f" delete {_STASH};"
    + """
  for (const root of roots(document, []))
    for (const field of root.querySelectorAll('[data-atlas-fill]'))
      field.removeAttribute('data-atlas-fill');
}"""
)

# Focuses the field `key`, and with `how` "select" selects what it holds, so typing replaces it;
# whether the field took the focus, or why it can't hold a value of `kind` (checked again here,
# just before typing, as the page may have changed the field since it was found).
FOCUS = (
    "(key, how, kind) => {"
    + FIELD_HELPERS
    + """
  const field = marked(key);
  if (!field) return 'no';
  const why = unfit(field, kind || '');
  if (why) return why;
  field.focus();
  if (how === 'select' && field.select) field.select();
  return field.getRootNode().activeElement === field ? 'yes' : 'no';
}"""
)

# Types `value` over what the field `key` holds, focused and selected in the same step, so it goes
# to that field alone: a key press or Chrome's Input.insertText goes to whatever holds the focus
# by then, and a frame of another site, in its own process, can take it in between. The events
# are Input.insertText's: a beforeinput the page may cancel (a code widget spreading the digits
# over a box each), then the text and an input. 'yes' once offered, 'no' when the field couldn't
# take the focus, or why it can't hold a value of `kind`.
_TYPE = (
    "(key, value, kind) => {"
    + FIELD_HELPERS
    + """
  const field = marked(key);
  if (!field) return 'no';
  const why = unfit(field, kind || '');
  if (why) return why;
  field.focus();
  if (field.getRootNode().activeElement !== field) return 'no';
  if (field.select) field.select();
  const view = field.ownerDocument.defaultView;
  const before = new view.InputEvent('beforeinput', {inputType: 'insertText', data: value,
    bubbles: true, cancelable: true, composed: true});
  if (field.dispatchEvent(before)) field.ownerDocument.execCommand('insertText', false, value);
  return 'yes';
}"""
)

# Whether the field `key` holds `wanted`: by its digits alone ("digits", as a mask spaces a number
# out), or exactly ("exact"; "force" sets it so first if it doesn't, while it fits `kind`).
_HOLDS = (
    "(key, wanted, how, kind) => {"
    + FIELD_HELPERS
    + """
  const field = marked(key);
  if (!field) return 'no';
  const holds = () => how === 'digits' ? field.value.replace(/\\D/g, '') === wanted
    : field.value === wanted || field.value.trim() === wanted;
  if (!holds() && how === 'force' && !unfit(field, kind || '')) setValue(field, wanted);
  return holds() ? 'yes' : 'no';
}"""
)


# What a script on a page that left its site answers instead of running.
_LEFT = "atlas-private-fill: left the site"


class UnloggedPage:
    """A page spoken to over Chrome's protocol directly, never through browser-use, whose own
    evaluate logs a script's arguments, which here are private values. Given a `site`, every
    script first checks the top page is still on it, in the same step as what it does, so a
    page that loaded another site's document since gets nothing (LeftSite); `location` is one
    thing a page's script can't redefine."""

    def __init__(self, send: CDPLibrary, session_id: str, *, site: str = "") -> None:
        self._send, self._session_id, self._site = send, session_id, site

    def anywhere(self) -> "UnloggedPage":
        """This page without the site check, for scripts that carry no private value."""
        return UnloggedPage(self._send, self._session_id)

    async def evaluate(self, script: str, *args: str) -> str:
        """`script` (a function) called with `args`; what it returned, or "" if it threw.
        LeftSite, nothing run, when the page is no longer on the site."""
        value = await self._returned(f"({script})({', '.join(json.dumps(each) for each in args)})")
        if value == _LEFT:
            raise LeftSite
        return value if isinstance(value, str) else json.dumps(value)

    async def _returned(self, call: str) -> object:
        if self._site:
            call = f"(window.top.location.origin === {json.dumps(self._site)} ? {call} : '{_LEFT}')"
        params: EvaluateParameters = {"expression": call, "returnByValue": True}
        answer = await self._send.Runtime.evaluate(params=params, session_id=self._session_id)
        return answer["result"].get("value", "")

    async def press_enter(self) -> None:
        """Enter pressed on the focused field."""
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

    async def backend_node(self, key: str) -> int | None:
        """The backend node of the field marked `key`: Chrome's own name for the element, which
        no script of the page can set or move; None when there is no such field."""
        send, on = self._send, self._session_id
        expression = f"({_MARKED})({json.dumps(key)})"
        if self._site:
            expression = (
                f"(window.top.location.origin === {json.dumps(self._site)} ? {expression} : null)"
            )
        params: EvaluateParameters = {"expression": expression, "objectGroup": _GROUP}
        try:
            answer = await send.Runtime.evaluate(params=params, session_id=on)
            object_id = answer["result"].get("objectId")
            if not object_id:
                return None
            described = await send.DOM.describeNode(params={"objectId": object_id}, session_id=on)
            return described["node"]["backendNodeId"]
        finally:
            await send.Runtime.releaseObjectGroup(params={"objectGroup": _GROUP}, session_id=on)

    async def holds_unreachable(self, how: str, target: str) -> FillReason | None:
        """Whether the field a selector or label names is behind a closed shadow root or in
        another site's frame, where no script of the page reaches; None if in neither."""
        send, on = self._send, self._session_id
        document = await send.DOM.getDocument(params={"depth": -1, "pierce": True}, session_id=on)
        for backend_node_id in credential_shadow.roots(document):
            with contextlib.suppress(Exception):
                if await self._in_root(backend_node_id, how, target):
                    return "closed_shadow_root"
        targets = await send.Target.getTargets()
        separate = {each["targetId"] for each in targets["targetInfos"] if each["type"] == "iframe"}
        for frame_id in _frame_ids(document):
            with contextlib.suppress(Exception):
                if await self._in_frame(frame_id, frame_id in separate, how, target):
                    return "other_site_frame"
        return None

    async def _in_root(self, backend_node_id: int, how: str, target: str) -> bool:
        send, on = self._send, self._session_id
        root = await send.DOM.resolveNode(
            params={"backendNodeId": backend_node_id, "objectGroup": _GROUP}, session_id=on
        )
        try:
            called = await send.Runtime.callFunctionOn(
                params={
                    "functionDeclaration": _IN_ROOT,
                    "objectId": root["object"].get("objectId", ""),
                    "arguments": [{"value": how}, {"value": target}],
                    "returnByValue": True,
                },
                session_id=on,
            )
        finally:
            await send.Runtime.releaseObjectGroup(params={"objectGroup": _GROUP}, session_id=on)
        return called["result"].get("value") == "yes"

    async def _in_frame(self, frame_id: str, separate: bool, how: str, target: str) -> bool:
        """Searched in the frame's own process when it has one, else in an isolated world."""
        send = self._send
        script: EvaluateParameters = {
            "expression": f"({_IN_FRAME})({json.dumps(how)}, {json.dumps(target)})",
            "returnByValue": True,
        }
        if separate:
            attached = await send.Target.attachToTarget(
                params={"targetId": frame_id, "flatten": True}
            )
            try:
                answer = await send.Runtime.evaluate(
                    params=script, session_id=attached["sessionId"]
                )
            finally:
                await send.Target.detachFromTarget(params={"sessionId": attached["sessionId"]})
        else:
            world = await send.Page.createIsolatedWorld(
                params={"frameId": frame_id, "worldName": _GROUP}, session_id=self._session_id
            )
            script["contextId"] = world["executionContextId"]
            answer = await send.Runtime.evaluate(params=script, session_id=self._session_id)
        return answer["result"].get("value") == "yes"


def _frame_ids(node: object) -> list[str]:
    """The frame of every iframe or frame element in a pierced DOM tree."""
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
    # A field that ignored the keys (it listens for others) is set as a script would set it.
    return (
        typing.how == "exact"
        and await chrome.evaluate(_HOLDS, typing.key, typing.typed, "force", typing.kind) == "yes"
    )


# Marks a snapshot's numbered element as `MARK_ELEMENT` does: with the fill's kind of value
# (`MarkField`), or with none (`MarkElement`, a password manager's fill).
type MarkElement = Callable[[int, str], Awaitable[str]]
type MarkField = Callable[[int, str, FieldKind], Awaitable[str]]


async def fill(
    asked: PrivateFillRequest,
    *,
    chrome: UnloggedPage,
    url: str,
    target_id: str,
    held: HeldFills,
    mark_element: MarkField,
) -> PrivateFillReceipt:
    """Type each of `asked.fields` into its target on the page at `url` (Chrome target
    `target_id`), and press Enter in a single one-time code's one-line field that took its value
    when asked to submit; each value typed is recorded in `held`. A field that doesn't fit its
    value's kind is refused. `mark_element(ref, key, kind)` marks a snapshot's numbered element
    as `MARK_ELEMENT` does, or raises ElementGone. WrongSite, nothing typed, when the page isn't
    on `asked.origin`; `chrome` checks it is still there in every step (`UnloggedPage(site=)`),
    and once it isn't, the fill stops and each field not filled yet is refused `left_site`."""
    origin = page_origin(url)
    if origin != asked.origin:
        raise WrongSite(
            f"The page in front is on {origin or 'no website'}, not {asked.origin}, so nothing "
            "was typed: open that site's page first."
        )
    with held.typing(target_id):
        receipts: list[FieldReceipt] = []
        kinds: list[str] = []
        submitted = False
        try:
            for field in asked.fields:
                receipt, kind = await _fill_field(field, chrome, mark_element, held, target_id)
                receipts.append(receipt)
                kinds.append(kind)
                if receipt.status == "filled":
                    held.filled(
                        target_id,
                        await chrome.backend_node(field.id),
                        field.value,
                        secret=field.kind in SECRET_KINDS,
                    )
            landed = receipts[0].status == "filled" and kinds[0] == "input"
            submitted = asked.submit_after_fill and landed and await _submit(chrome, receipts[0].id)
        except LeftSite:
            # Every step checks the site first, so nothing went to another site's page.
            receipts += [_refused(each, "left_site") for each in asked.fields[len(receipts) :]]
        finally:
            with contextlib.suppress(Exception):
                async with asyncio.timeout(5):
                    await chrome.evaluate(UNMARK)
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
    try:
        for field in asked.fields:
            reason, kind = await _located(field.id, field.target, field.kind, chrome, mark_element)
            if reason is None:
                checks.append(FieldCheck(id=field.id, status="reachable", one_line=kind == "input"))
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
            f"The page in front moved off {asked.origin} while its fields were checked: read it "
            "again."
        ) from None
    finally:
        with contextlib.suppress(Exception):
            async with asyncio.timeout(5):
                await chrome.evaluate(UNMARK)
    return PrivatePreflight(fields=checks)


async def _located(
    key: str, target: FillTarget, kind: FieldKind, chrome: UnloggedPage, mark_element: MarkField
) -> tuple[FillReason | Literal["missing"] | None, str]:
    """Finds the field `target` names and marks it `key`: why it can't be typed in, or hold a
    value of `kind` (None if it can), and the kind of field it is ("input", "textarea" or "")."""
    how, words = ("selector", target.selector) if target.selector else ("label", target.label or "")
    try:
        if target.ref is not None:
            answer = await mark_element(target.ref, key, kind)
        else:
            answer = await chrome.evaluate(_LOCATE, key, how, words, kind)
    except ElementGone:
        answer = ""
    found = json.loads(answer or '{"missing": true}')
    if found.get("left_site"):
        raise LeftSite
    if found.get("missing"):
        unreachable = None if target.ref is not None else await chrome.holds_unreachable(how, words)
        return unreachable or "missing", ""
    if found.get("refused"):
        return found["refused"], ""
    return None, str(found.get("kind", ""))


async def _fill_field(
    field: PrivateField,
    chrome: UnloggedPage,
    mark_element: MarkField,
    held: HeldFills,
    target_id: str,
) -> tuple[FieldReceipt, str]:
    """How filling `field` went, and the kind of field it went in ("input", "textarea" or "").
    Once anything may be typed, the value is held for the page in `target_id` (its answers hide
    it), whether or not the field takes it; one it didn't take is taken out of every field."""
    reason, kind = await _located(field.id, field.target, field.kind, chrome, mark_element)
    if reason == "missing":
        return FieldReceipt(id=field.id, status="missing", detail=_MISSING), ""
    if reason is not None:
        return _refused(field, reason), ""
    value = field.value.get_secret_value()
    if kind == "input" and ("\n" in value or "\r" in value):
        return _refused(field, "one_line"), kind
    await chrome.evaluate(_PROTECT, field.id)
    await chrome.evaluate(_BEFORE)
    try:
        taken = await type_in(
            chrome,
            _typing(field.id, value, field.kind),
            may_type=lambda: held.filled(
                target_id, None, field.value, secret=field.kind in SECRET_KINDS
            ),
        )
    except Unfit as unfit:
        return _refused(field, unfit.reason), kind
    if not taken:
        await chrome.evaluate(_UNDO, field.id)
        return _refused(field, "not_taken"), kind
    return FieldReceipt(id=field.id, status="filled"), kind


async def _submit(chrome: UnloggedPage, key: str) -> bool:
    """Enter pressed in the field marked `key`, once it has the focus; whether it was."""
    if await chrome.evaluate(FOCUS, key, "select") != "yes":
        return False
    await chrome.press_enter()
    return True


def _typing(key: str, value: str, kind: FieldKind) -> Typing:
    if re.fullmatch(r"[\d\s-]*\d[\d\s-]*", value):
        return Typing(key, value, "digits", (re.sub(r"\D", "", value),), kind)
    return Typing(key, value, "exact", (value,), kind)


def _refused(field: PrivateField, reason: FillReason) -> FieldReceipt:
    return FieldReceipt(id=field.id, status="refused", reason=reason, detail=_DETAILS[reason])
