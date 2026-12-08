"""What the Screen of Atlas's Chrome needs of a task's Chrome: where to connect beside
browser-use, which tab Atlas works in and the layout it works at, moving Atlas to the tab the
user left, and carrying the tab's form across a restart into or out of a window
(docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md).
"""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any, cast

from browser_use.browser.events import SwitchTabEvent
from pydantic import BaseModel

from cloud_computer.answer_hiding import holds_any
from cloud_computer.browser_session_state import open_tabs
from cloud_computer.browser_startup import ReadySession
from cloud_computer.chrome import Chrome

_LOG = logging.getLogger(__name__)

_CONTROLS = """
const skipped = new Set(["password", "file", "hidden", "submit", "button", "reset", "image"]);
const isEditable = (el) => {
  if (!el || el.nodeType !== 1) return false;
  if (el.matches("input, textarea, select")) return false;
  const attr = el.getAttribute("contenteditable");
  if (attr === null || attr === "false") return false;
  const parent = el.parentElement;
  return !(parent && parent.isContentEditable);
};
const walkControls = (root, out) => {
  for (const el of root.querySelectorAll("*")) {
    if (el.matches("input, textarea, select")) {
      if (!skipped.has(el.type)) out.push(el);
    } else if (isEditable(el)) {
      out.push(el);
    }
    if (el.shadowRoot) walkControls(el.shadowRoot, out);
  }
};
const controls = () => {
  const named = new Map(), kinds = new Map(), found = [], all = [];
  walkControls(document, all);
  for (const control of all) {
    const editable = isEditable(control);
    const tag = editable ? "contenteditable" : control.localName;
    const type = editable ? "contenteditable" : (control.type || "");
    const fieldName = editable ? (control.getAttribute("aria-label") || "") : (control.name || "");
    const name = `${type} ${fieldName}`, kind = `${tag} ${type}`;
    named.set(name, [...(named.get(name) ?? []), control]);
    kinds.set(kind, [...(kinds.get(kind) ?? []), control]);
    const nth_named = named.get(name).length - 1, nth_kind = kinds.get(kind).length - 1;
    found.push({control, tag, type, fieldName, nth_named, nth_kind, editable});
  }
  return {named, kinds, found};
};
"""

READ_FORM_JS = f"""(() => {{
{_CONTROLS}
  const fields = controls().found.map((item) => {{
    const {{control, tag, type, fieldName, nth_named, nth_kind, editable}} = item;
    const field = {{
      tag, type, id: control.id || "", name: fieldName,
      nth_named, nth_kind,
    }};
    if (editable) field.value = control.innerText ?? control.textContent ?? "";
    else if (control.type === "checkbox" || control.type === "radio")
      field.checked = control.checked;
    else if (control.localName === "select")
      field.selected = [...control.options].flatMap((option, at) => option.selected ? [at] : []);
    else field.value = control.value;
    return field;
  }});
  return {{url: location.href, fields, scroll_x: scrollX, scroll_y: scrollY}};
}})()"""

FILL_FORM_JS = f"""((form) => {{
  const samePage = (a, b) => {{
    if (a === b) return true;
    try {{
      const u1 = new URL(a), u2 = new URL(b);
      return u1.origin === u2.origin && u1.pathname === u2.pathname;
    }} catch {{
      return false;
    }}
  }};
  if (!samePage(location.href, form.url)) return null;
{_CONTROLS}
  const {{named, kinds, found}} = controls();
  const byIdMap = new Map();
  for (const item of found) {{
    if (item.control.id && !byIdMap.has(item.control.id)) byIdMap.set(item.control.id, item);
  }}
  const taken = new Set();
  const free = (control) => control && !taken.has(control) ? control : null;
  const find = (field) => {{
    const byId = field.id && byIdMap.get(field.id);
    if (byId && byId.tag === field.tag && byId.type === field.type && free(byId.control))
      return byId.control;
    const byName = field.name && named.get(`${{field.type}} ${{field.name}}`)?.[field.nth_named];
    if (free(byName)) return byName;
    return free(kinds.get(`${{field.tag}} ${{field.type}}`)?.[field.nth_kind]);
  }};
  const own = {{input: HTMLInputElement, textarea: HTMLTextAreaElement}};
  const set = (control, property, value) => Object.getOwnPropertyDescriptor(
    own[control.localName].prototype, property).set.call(control, value);
  const left = [];
  form.fields.forEach((field, at) => {{
    const control = find(field);
    if (!control) return left.push(at);
    taken.add(control);
    if (field.tag === "contenteditable") {{
      const current = control.innerText ?? control.textContent ?? "";
      if (current === (field.value ?? "")) return;
      control.textContent = field.value ?? "";
    }} else if (field.checked != null) {{
      if (control.checked === field.checked) return;
      set(control, "checked", field.checked);
    }} else if (field.selected != null) {{
      const options = [...control.options];
      if (options.every((option, at) => option.selected === field.selected.includes(at))) return;
      options.forEach((option, at) => {{ option.selected = field.selected.includes(at); }});
    }} else {{
      if (control.value === field.value) return;
      set(control, "value", field.value);
    }}
    control.dispatchEvent(new Event("input", {{bubbles: true}}));
    control.dispatchEvent(new Event("change", {{bubbles: true}}));
  }});
  scrollTo(form.scroll_x, form.scroll_y);
  return left;
}})"""


class FormField(BaseModel, frozen=True):
    tag: str
    type: str
    id: str
    name: str
    nth_named: int
    nth_kind: int
    value: str | None = None
    checked: bool | None = None
    selected: list[int] | None = None


class TabForm(BaseModel, frozen=True):
    """What the forms of a tab's page hold and where it is scrolled, never passwords, files or
    hidden fields; kept in memory only."""

    url: str
    fields: list[FormField]
    scroll_x: float
    scroll_y: float

    def without(self, values: set[str]) -> "TabForm":
        kept = [each for each in self.fields if not holds_any(each.value or "", values)]
        return self.model_copy(update={"fields": kept})


class BrowserScreen:
    def __init__(
        self,
        chrome: Chrome,
        session: Callable[[], ReadySession | None],
        parked: Callable[[], set[str]],
        dispatch: Callable[[ReadySession, object], Awaitable[object]],
    ) -> None:
        self._chrome = chrome
        self._session = session
        self._parked = parked
        self._dispatch = dispatch

    @property
    def devtools_socket(self) -> str:
        """Chrome's browser-wide remote-control socket ("" before it starts)."""
        return self._chrome.browser_socket

    @property
    def front_tab(self) -> str | None:
        """The tab Atlas works in; None before Chrome starts."""
        session = self._session()
        return session.agent_focus_target_id if session else None

    @property
    def layout(self) -> tuple[int, int, float] | None:
        """The width, height and pixel ratio browser-use lays Atlas's pages out at, None when the
        page takes the window's own size."""
        session = self._session()
        profile = session.browser_profile if session else None
        if profile is None or profile.no_viewport or profile.viewport is None:
            return None
        return profile.viewport.width, profile.viewport.height, profile.device_scale_factor or 1.0

    async def lay_out_again(self, target_id: str) -> None:
        """Tab `target_id` at browser-use's own layout, set through browser-use's connection:
        Chrome drops a layout once the connection that set it lets go of the tab."""
        session = self._session()
        if session is None:
            return
        cdp = await session.get_or_create_cdp_session(target_id, focus=False)
        emulation = session.cdp_client.send.Emulation
        await emulation.clearDeviceMetricsOverride(session_id=cdp.session_id)
        if (layout := self.layout) is not None:
            width, height, scale = layout
            await emulation.setDeviceMetricsOverride(
                params={
                    "width": width,
                    "height": height,
                    "deviceScaleFactor": scale,
                    "mobile": False,
                },
                session_id=cdp.session_id,
            )

    async def bring_to_front(self, target_id: str) -> None:
        """Atlas works in tab `target_id` from now on, unless it is parked, gone or already
        Atlas's."""
        session = self._session()
        if (
            session is None
            or target_id == session.agent_focus_target_id
            or target_id in self._parked()
            or target_id not in {target for target, _ in await open_tabs(session)}
        ):
            return
        await self._dispatch(session, SwitchTabEvent(target_id=target_id))

    async def form(self) -> TabForm | None:
        """What the forms of the tab in front hold, None when it can't be read."""
        try:
            async with asyncio.timeout(2):
                return TabForm.model_validate(await self._evaluate(READ_FORM_JS))
        except Exception:  # noqa: BLE001 - a Chrome that is gone or a page that won't answer carries nothing
            _LOG.debug("The tab's form couldn't be read", exc_info=True)
            return None

    async def fill(self, form: TabForm, *, for_at_most: float = 3.0) -> None:
        """Put `form` back in the tab in front once it shows the same page, retrying while the page
        builds its fields: through each control's own setter, with the `input` and `change` a
        page's script listens for."""
        loop = asyncio.get_running_loop()
        until = loop.time() + for_at_most
        try:
            while True:
                left = await self._evaluate(f"({FILL_FORM_JS})({json.dumps(form.model_dump())})")
                if left is not None:
                    at = cast(list[int], left)
                    form = form.model_copy(update={"fields": [form.fields[i] for i in at]})
                    if not at:
                        return
                if loop.time() >= until:
                    _LOG.debug("%d fields of the tab's form weren't found", len(form.fields))
                    return
                await asyncio.sleep(0.25)
        except Exception:  # noqa: BLE001 - a form not put back leaves the page as Chrome opened it
            _LOG.debug("The tab's form couldn't be put back", exc_info=True)

    async def _evaluate(self, expression: str) -> object:
        session = self._session()
        if session is None:
            raise RuntimeError("Chrome isn't running.")
        cdp = await session.get_or_create_cdp_session(focus=False)
        answer = cast(
            dict[str, Any],
            await session.cdp_client.send.Runtime.evaluate(
                params={"expression": expression, "returnByValue": True},
                session_id=cdp.session_id,
            ),
        )
        if "exceptionDetails" in answer:
            raise RuntimeError(answer["exceptionDetails"].get("text", "The page's script failed."))
        return answer["result"].get("value")


async def front_tab_in_front(session: ReadySession) -> None:
    """Chrome can open its window on another tab than the one browser-use works in."""
    if focus := session.agent_focus_target_id:
        await session.cdp_client.send.Target.activateTarget(params={"targetId": focus})
