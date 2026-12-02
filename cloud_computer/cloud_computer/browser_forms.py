"""Guarded browser form edits and feedback about values and states a website accepted."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol, cast

from browser_use.browser.events import TypeTextEvent
from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
)

from cloud_computer.browser_conditions import DISABLED
from cloud_computer.browser_errors import NotAllowed, RepTookOver
from cloud_computer.browser_interactions import CENTRE
from cloud_computer.browser_startup import ReadySession
from cloud_computer.contracts import ControlOutcome, InputOutcome
from cloud_computer.credentials import refuse_filled_credentials
from cloud_computer.human_input import Send, erase, type_text
from cloud_computer.page_calls import call_on


@dataclass(frozen=True)
class Feedback:
    input: InputOutcome | None = None
    control: ControlOutcome | None = None


class Edit(Protocol):
    async def observed(self, session: ReadySession) -> Feedback:
        """Read from the freshly captured node map; the caller must privacy-audit afterward.

        Implementations may read live values from those original nodes before returning.
        """
        ...


@dataclass(frozen=True)
class FieldEdit:
    backend_node_id: int
    target_id: str
    expected: str
    autocomplete: bool

    async def observed(self, session: ReadySession) -> Feedback:
        """Bind to the captured node; preserve live editable text before the caller privacy-audits.

        Ordinary input values come from that DOM snapshot, never an earlier SDK result.
        """
        for node in (await session.get_selector_map()).values():
            if (node.backend_node_id, node.target_id) != (self.backend_node_id, self.target_id):
                continue
            accepted = node.attributes.get("value", "")
            if node.tag_name.lower() not in ("input", "textarea"):
                accepted = await call_on(
                    session,
                    node.backend_node_id,
                    "function() { return this.isContentEditable ? this.innerText : ''; }",
                )
            return Feedback(
                input=InputOutcome(
                    value=accepted[:500],
                    matches=accepted == self.expected,
                    autocomplete=self.autocomplete,
                    truncated=len(accepted) > 500,
                )
            )
        return Feedback()


def still_held(epoch: Callable[[], int]) -> Callable[[], bool]:
    """Whether Atlas still holds the computer as it does now, by its control `epoch`, which a Take
    over asked for changes at once (`Control.interrupt`)."""
    held = epoch()
    return lambda: epoch() == held


async def edit_field(
    session: ReadySession,
    node: EnhancedDOMTreeNode,
    text: str,
    *,
    append: bool,
    dispatch: Callable[[ReadySession, object], Awaitable[object]],
    ours: Callable[[], bool],
) -> FieldEdit:
    """Edit a checked field; the caller audits the page again before returning its value.
    Typing stops between keys (RepTookOver) once `ours` (`still_held` as the action began) says
    the user took over, so a Take over asked for before the first key stops it too."""
    if "\n" in text and node.tag_name.lower() == "input":
        raise NotAllowed("A one-line field cannot hold a line break; no text was entered.")
    attributes = node.attributes or {}
    if (
        append
        and node.tag_name.lower() == "input"
        and attributes.get("type", "text")
        not in (
            "text",
            "search",
            "url",
            "tel",
            "password",
        )
    ):
        raise NotAllowed(
            "This field cannot safely append text; replace its complete value instead."
        )
    autocomplete = attributes.get("role") == "combobox" or attributes.get(
        "aria-autocomplete", "none"
    ) not in ("", "none")
    previous = await _suggestions(session, node) if autocomplete else ""
    before = (
        await call_on(
            session,
            node.backend_node_id,
            """function() {
                this.focus();
                if (this.setSelectionRange) {
                    this.setSelectionRange(this.value.length, this.value.length);
                } else if (this.isContentEditable) {
                    const range = document.createRange();
                    range.selectNodeContents(this); range.collapse(false);
                    const selection = window.getSelection();
                    selection.removeAllRanges(); selection.addRange(range);
                }
                return this.value ?? this.innerText ?? '';
            }""",
        )
        if append
        else ""
    )
    if append and not text:
        pass
    elif _set_whole(node):
        # A date, time, colour or range control, or a date picker: browser-use sets its value.
        await dispatch(session, TypeTextEvent(node=node, text=text, clear=not append))
    else:
        if not append:
            await call_on(session, node.backend_node_id, _SELECT_ALL)
        cdp = await session.cdp_client_for_node(node)

        async def send(method: str, params: dict[str, Any]) -> object:
            return await cdp.cdp_client.send_raw(method, params, session_id=cdp.session_id)

        holds_focus = await _focus_check(send, node.backend_node_id)

        async def still(typed: int) -> None:
            if not ours():
                raise RepTookOver(
                    f"The user took over while Atlas was typing ({typed} of {len(text)} "
                    "characters typed), so typing stopped there: read the page again once they "
                    f"hand it back. Tell the user {typed} of {len(text)} characters went in."
                )
            if not await holds_focus():
                raise NotAllowed(
                    f"The focus left the field while typing ({typed} of {len(text)} characters "
                    "typed, the last few maybe elsewhere), so typing stopped there: read the "
                    "page again before going on."
                )

        # One key at a time at a person's pace, over the selected text it replaces; a line
        # break goes in as text, never as Enter (`human_input.type_text`). Typing stops when
        # the user takes over or the field loses the focus, so no key lands elsewhere.
        await (type_text(send, text, still=still) if text else erase(send))
    if autocomplete:
        await _suggestions(session, node, previous=previous)
    return FieldEdit(node.backend_node_id, node.target_id, before + text, autocomplete)


# Whether the element keeps the focus, followed through open shadow roots; an editable area
# keeps it while the focus is in it, or on the editable area around it.
HOLDS_FOCUS = """function() {
    let focused = document.activeElement;
    while (focused && focused.shadowRoot && focused.shadowRoot.activeElement)
        focused = focused.shadowRoot.activeElement;
    if (!focused) return false;
    if (focused === this) return true;
    return (this.isContentEditable && this.contains(focused))
        || (focused.isContentEditable && focused.contains(this));
}"""


async def _focus_check(send: Send, backend_node_id: int) -> Callable[[], Awaitable[bool]]:
    """Whether the element `backend_node_id` keeps the focus, asked over `send`'s session."""
    await send("DOM.getDocument", {"depth": 0})
    resolved = cast(
        dict[str, Any], await send("DOM.resolveNode", {"backendNodeId": backend_node_id})
    )
    object_id = resolved["object"]["objectId"]

    async def holds_focus() -> bool:
        called = cast(
            dict[str, Any],
            await send(
                "Runtime.callFunctionOn",
                {"objectId": object_id, "functionDeclaration": HOLDS_FOCUS, "returnByValue": True},
            ),
        )
        return called.get("result", {}).get("value") is True

    return holds_focus


_SELECT_ALL = """function() {
    this.focus();
    if (this.setSelectionRange) this.setSelectionRange(0, this.value.length);
    else if (this.isContentEditable) {
        const range = document.createRange(); range.selectNodeContents(this);
        const selection = window.getSelection();
        selection.removeAllRanges(); selection.addRange(range);
    }
    return '';
}"""
# Controls browser-use fills by setting their value, since typing into them key by key fails:
# its `_requires_direct_value_assignment`.
_WHOLE_TYPES = frozenset({"date", "time", "datetime-local", "month", "week", "color", "range"})
_PICKERS = ("datepicker", "daterangepicker", "datetimepicker", "bootstrap-datepicker")
_PICKER_MARKS = ("data-datepicker", "data-date-format", "data-provide")


def _set_whole(node: EnhancedDOMTreeNode) -> bool:
    attributes = node.attributes or {}
    if node.tag_name.lower() != "input":
        return False
    kind = attributes.get("type", "").lower()
    if kind in _WHOLE_TYPES:
        return True
    return kind in ("text", "") and (
        any(picker in attributes.get("class", "").lower() for picker in _PICKERS)
        or any(mark in attributes for mark in _PICKER_MARKS)
    )


async def _suggestions(
    session: ReadySession, node: EnhancedDOMTreeNode, *, previous: str | None = None
) -> str:
    return await call_on(
        session,
        node.backend_node_id,
        """function(previous, wait) {
            const ids = (this.getAttribute('aria-controls') || '').split(/\\s+/).filter(Boolean);
            if (!ids.length) return '';
            const root = this.getRootNode(), doc = this.ownerDocument;
            function fingerprint() {
                return ids.map(id => {
                    const list = root.getElementById?.(id) || doc.getElementById(id);
                    return list?.innerHTML.slice(0, 10000) || '';
                }).join('\\n');
            }
            if (wait !== 'yes') return fingerprint();
            return new Promise(resolve => {
                let timer;
                const observer = new MutationObserver(check);
                function finish() { observer.disconnect(); clearTimeout(timer); resolve(''); }
                function check() {
                    if (fingerprint() === previous) return;
                    for (const id of ids) {
                        const list = root.getElementById?.(id) || doc.getElementById(id);
                        const option = list?.querySelector('[role="option"],option');
                        if (option?.checkVisibility()) { finish(); return; }
                    }
                }
                observer.observe(doc, {subtree:true, childList:true, attributes:true});
                timer = setTimeout(finish, 400);
                check();
            });
        }""",
        previous or "",
        "yes" if previous is not None else "no",
    )


_CHECKED = """function() {
 const native = this instanceof HTMLInputElement && ['checkbox','radio'].includes(this.type);
 const role = this.getAttribute('role');
 const aria = this.getAttribute('aria-checked');
 return JSON.stringify({supported: native || ['checkbox','radio','switch'].includes(role),
   radio: native ? this.type === 'radio' : role === 'radio',
   checked: native ? this.checked : (aria === 'true' ? true : aria === 'false' ? false : null),
   mixed: !!this.indeterminate || aria === 'mixed',
   disabled: (__DISABLED__)(this)});
}""".replace("__DISABLED__", DISABLED)


@dataclass(frozen=True)
class CheckedEdit:
    node: EnhancedDOMTreeNode
    desired: bool

    async def needs_change(self, session: ReadySession) -> bool:
        """Refuse ambiguous controls before input; an already desired state is a no-op."""
        state = await self._state(session)
        if (
            not state.get("supported")
            or state.get("mixed")
            or state.get("disabled")
            or not isinstance(state.get("checked"), bool)
        ):
            raise NotAllowed(
                "Use an enabled checkbox/radio with a definite checked state; no click was sent."
            )
        if state.get("radio") and not self.desired:
            raise NotAllowed(
                "A radio cannot be unchecked directly; choose another option in its group."
            )
        return state["checked"] != self.desired

    async def observed(self, session: ReadySession) -> Feedback:
        for node in (await session.get_selector_map()).values():
            if (node.target_id, node.backend_node_id) == (
                self.node.target_id,
                self.node.backend_node_id,
            ):
                state = await self._state(session)
                value = state.get("checked")
                checked = value if isinstance(value, bool) else None
                return Feedback(
                    control=ControlOutcome(
                        checked=checked,
                        matches=checked == self.desired if checked is not None else None,
                    )
                )
        return Feedback(
            control=ControlOutcome(detail="The control was replaced; verify the new page.")
        )

    async def _state(self, session: ReadySession) -> dict[str, object]:
        raw = await call_on(session, self.node.backend_node_id, _CHECKED)
        return cast(dict[str, object], json.loads(raw))


_SELECT_MANY = """function(requested) {
 if (!(this instanceof HTMLSelectElement) || !this.multiple || this.matches(':disabled'))
   return JSON.stringify({error: 'Use an enabled native multiple-select control.'});
 if (!(CENTRE).call(this, 'scroll'))
   return JSON.stringify({error: 'The selection control is covered, invisible or unsupported.'});
 const wanted = JSON.parse(requested), all = [...this.options], chosen = new Set();
 for (const word of wanted) {
   let matches = all.filter(option => option.value === word);
   if (!matches.length) matches = all.filter(option => option.textContent.trim() === word);
   if (matches.length !== 1 || matches[0].matches(':disabled'))
     return JSON.stringify({error: 'Every choice must identify exactly one enabled option.'});
   chosen.add(matches[0]);
 }
 const expected = all.filter(option => chosen.has(option)).map(option => option.value);
 const changed = all.some(option => option.selected !== chosen.has(option));
 if (changed) {
   for (const option of all) option.selected = chosen.has(option);
   this.dispatchEvent(new Event('input', {bubbles:true}));
   this.dispatchEvent(new Event('change', {bubbles:true}));
 }
 return JSON.stringify({expected});
}"""


@dataclass(frozen=True)
class SelectionEdit:
    node: EnhancedDOMTreeNode
    expected: tuple[str, ...]

    async def observed(self, session: ReadySession) -> Feedback:
        for node in (await session.get_selector_map()).values():
            if (node.target_id, node.backend_node_id) != (
                self.node.target_id,
                self.node.backend_node_id,
            ):
                continue
            raw = await call_on(
                session,
                node.backend_node_id,
                """function() {
                    return JSON.stringify([...this.selectedOptions].map(option => option.value));
                }""",
            )
            values = cast(list[str], json.loads(raw))
            omitted = len(values) > 50 or any(len(value) > 500 for value in values)
            return Feedback(
                control=ControlOutcome(
                    selected=[value[:500] for value in values[:50]],
                    matches=tuple(values) == self.expected,
                    detail="Some selected values were truncated." if omitted else "",
                )
            )
        return Feedback(
            control=ControlOutcome(detail="The selection was replaced; verify the new page.")
        )


async def select_many(
    session: ReadySession, node: EnhancedDOMTreeNode, options: list[str]
) -> SelectionEdit:
    """Validate every native choice before changing any, then verify without a corrective click."""
    await refuse_filled_credentials(await session.must_get_current_page(), admit_own_fills=True)
    raw = await call_on(
        session, node.backend_node_id, _SELECT_MANY.replace("CENTRE", CENTRE), json.dumps(options)
    )
    result = cast(dict[str, object], json.loads(raw))
    if result.get("error"):
        raise NotAllowed(str(result["error"]))
    return SelectionEdit(node, tuple(cast(list[str], result["expected"])))
