"""A send on a website waits for the user's yes
(docs/adr/2026-10-10-a-browser-send-is-parked-until-the-rep-approves.md).
"""

import json
import re
from dataclasses import dataclass
from typing import cast

from cloud_computer.browser_errors import MustPropose

# Which labels count as a send, and why: this file's ADR, Since (2026-10-29).
_SEND_WORDS = (
    "send",
    "submit",
    "post",
    "publish",
    "reply",
    "pay",
    "buy",
    "purchase",
    "order",
    "checkout",
    "confirm",
    "reserve",
    "subscribe",
    "connect",
    "invite",
    "apply",
    "accept",
    "delete",
    "unsubscribe",
    "upgrade",
    "downgrade",
    "rsvp",
)
_SCHEDULED = (
    "ride",
    "pickup",
    "pick-up",
    "delivery",
    "appointment",
    "demo",
    "call",
    "visit",
    "tour",
    "consultation",
)
_SEND_COMMANDS = (
    "book",
    "request",
    "register",
    rf"schedule(\s*$|\s+(a\s+|an\s+|my\s+|your\s+|the\s+)?({'|'.join(_SCHEDULED)})s?)",
)
_SEND_PHRASES = (
    r"check out(\s+(now|securely))?\s*$",
    r"complete\s+(my\s+|your\s+)?(booking|reservation|order|purchase|payment)",
    r"start\s+(my\s+|your\s+|a\s+)?(free\s+)?(subscription|membership|trial)",
    r"(cancel|end)\s+(\S+\s+){0,2}?(subscriptions?|memberships?|plan|trial|renewal|orders?"
    r"|items?|booking|reservation|appointment)\b",
    r"(finish|complete)\s+(my\s+|the\s+)?cancellation",
    r"turn\s+off\s+auto-?\s*renew",
    r"(change|switch)\s+(my\s+|your\s+)?plan\b",
    r"get\s+(my\s+|your\s+)?tickets?\b",
    r"wait[\s-]?list\b",
    r"notify\s+me\b",
    r"(continue|proceed)\b[^\n]*[$€£¥₹]\s?\d",
)
_SENDS = re.compile(
    "|".join(
        [
            rf"\b({'|'.join(_SEND_WORDS)})\b",
            rf"^\s*({'|'.join(_SEND_COMMANDS)})\b",
            *(rf"\b{phrase}" for phrase in _SEND_PHRASES),
        ]
    ),
    re.IGNORECASE | re.MULTILINE,
)

# The key names browser-use's SendKeysEvent presses as Enter (its aliases), and the keypad's.
_ENTER_KEYS = frozenset({"enter", "return", "numpadenter"})
_SPACE_KEYS = frozenset({"space", "spacebar"})

_UNSEEN = (
    "The focused field sits in a frame from another site, where Atlas can't see what that key "
    "would press: click the send button in it by its number instead, or propose it with "
    "ProposeElementClick, so the user approves it first."
)

_SAYS = """[el.getAttribute("aria-label"),
    ...(el.getAttribute("aria-labelledby") || "").split(/\\s+/).filter(Boolean)
      .map((id) => el.getRootNode().getElementById(id)).filter(Boolean).map((e) => e.innerText),
    el.getAttribute("title"), el.innerText, el.value]
    .filter((said) => typeof said === "string" && said.trim()).map((said) => said.trim())"""

_UP = """(e) => e.parentElement || (e.parentNode && e.parentNode.host)
  || (e.parentNode === e.ownerDocument && (e.ownerDocument.defaultView || {}).frameElement)
  || null"""

_FOCUSED_IN = """(el) => {
  for (;;) {
    if (el && el.shadowRoot && el.shadowRoot.activeElement) {
      el = el.shadowRoot.activeElement;
    } else if (el && (el.tagName === "IFRAME" || el.tagName === "FRAME")) {
      let inside = null;
      try { inside = el.contentDocument; } catch (error) { inside = null; }
      if (!inside) return undefined;
      el = inside.activeElement;
    } else {
      return el;
    }
  }
}"""

_FORM_OF = (
    """(el) => {
  if (el.form) return el.form;
  for (let e = el; e; e = ("""
    + _UP
    + """)(e)) if (e.tagName === "FORM") return e;
  return null;
}"""
)

# Enter in a one-line field clicks its form's default button: the browser's implicit submission.
_PRESSED = (
    """(el, key) => {
  const up = """
    + _UP
    + """;
  const controls = 'button, a[href], input[type="submit"], input[type="button"], '
    + 'input[type="image"], [role="button"], [role="link"], [role="menuitem"]';
  const field = (e) => e.isContentEditable || e.matches("textarea, select")
    || (e.tagName === "INPUT" && !["submit", "button", "image", "reset"]
      .includes((e.type || "text").toLowerCase()));
  if (key === "other") return [];
  if (el === undefined) return null;
  if (!el || !el.matches) return [];
  const own = el.closest(controls);
  if (!key) return field(el) ? [] : [own || el];
  if (own && !field(el)) return [own];
  if (key !== "enter" || !field(el)) return [];
  const form = ("""
    + _FORM_OF
    + """)(el);
  if (form && el.tagName === "INPUT") {
    const submits = 'button:not([type]), button[type="submit"], input[type="submit"], '
      + 'input[type="image"]';
    const button = [...form.elements].find((e) => e.matches(submits));
    return button ? [button] : [];
  }
  if (form) return [...form.querySelectorAll(controls)];
  for (let around = up(el); around; around = up(around)) {
    const near = [...around.querySelectorAll(controls)].filter((e) => !el.contains(e));
    if (near.length) return near;
  }
  return [];
}"""
)

MARK_BUTTON = (
    """function (id) {
  const el = this;
  el.setAttribute("data-atlas-button", id);
  return """
    + _SAYS
    + """[0] || "";
}"""
)

LABELS = (
    """function () {
  const el = this;
  return JSON.stringify("""
    + _SAYS
    + """);
}"""
)

PRESSES = (
    """function (key) {
  const target = key ? ("""
    + _FOCUSED_IN
    + """)(this) : this;
  const pressed = ("""
    + _PRESSED
    + """)(target, key);
  return JSON.stringify(pressed && pressed.map((el) => """
    + _SAYS
    + """));
}"""
)

MARK_PRESSED = (
    """function (key, index, id) {
  const target = key ? ("""
    + _FOCUSED_IN
    + """)(this) : this;
  const el = (("""
    + _PRESSED
    + """)(target, key) || [])[Number(index)];
  return el ? ("""
    + MARK_BUTTON
    + """).call(el, id) : "";
}"""
)

_ROOTS = """() => {
  const roots = [];
  const visit = (root) => {
    roots.push(root);
    for (const el of root.querySelectorAll("*")) {
      if (el.shadowRoot) visit(el.shadowRoot);
      if (el.tagName === "IFRAME" || el.tagName === "FRAME") {
        let inside = null;
        try { inside = el.contentDocument; } catch (error) { inside = null; }
        if (inside) visit(inside);
      }
    }
  };
  visit(document);
  return roots;
}"""

FIND = (
    """(selector) => {
  for (const root of ("""
    + _ROOTS
    + """)()) {
    const el = root.querySelector(selector);
    if (el) return el;
  }
  return null;
}"""
)

RECORD_FIELDS = (
    """(id) => {
  const button = ("""
    + FIND
    + """)(`[data-atlas-button="${id}"]`);
  const scope = (button && ("""
    + _FORM_OF
    + """)(button)) || document;
  // Whether a shadow root or frame document lies inside the scope: the element holding it does.
  const inside = (root) => {
    for (let at = root; at !== scope; ) {
      const holder = at.host || (at.defaultView && at.defaultView.frameElement);
      if (!holder) return false;
      if (scope.contains(holder)) return true;
      at = holder.getRootNode();
    }
    return true;
  };
  const roots = ("""
    + _ROOTS
    + """)().filter((root) => root !== scope && inside(root));
  const skip = new Set(["password", "hidden", "submit", "button", "checkbox", "radio", "file",
    "image", "reset"]);
  const editable = [scope, ...roots].flatMap((root) => [...root.querySelectorAll(
    'input, textarea, [contenteditable=""], [contenteditable="true"]')])
    .filter((el) => !skip.has((el.type || "").toLowerCase()) && el.getClientRects().length > 0);
  const seen = {};
  return JSON.stringify(editable.map((el, i) => {
    el.setAttribute("data-atlas-field", `${id}-${i}`);
    let label = ((el.labels && el.labels[0] && el.labels[0].innerText)
      || el.getAttribute("aria-label") || el.placeholder || el.name || `Field ${i + 1}`).trim();
    seen[label] = (seen[label] || 0) + 1;
    if (seen[label] > 1) label = `${label} (${seen[label]})`;
    const value = el.isContentEditable ? el.innerText : el.value;
    return { label, value, marker: `${id}-${i}`, one_line: el.tagName === "INPUT" };
  }));
}"""
)

# The native value setter, which frameworks watching a field read; never key presses (Enter).
_PUT = """(el, words) => {
  const view = el.ownerDocument.defaultView;
  el.focus();
  if (el.isContentEditable) {
    const all = el.ownerDocument.createRange();
    all.selectNodeContents(el);
    const selection = view.getSelection();
    selection.removeAllRanges();
    selection.addRange(all);
    el.ownerDocument.execCommand("insertText", false, words);
  } else {
    const kind = el.tagName === "TEXTAREA" ? view.HTMLTextAreaElement : view.HTMLInputElement;
    Object.getOwnPropertyDescriptor(kind.prototype, "value").set.call(el, words);
    el.dispatchEvent(new view.Event("input", { bubbles: true }));
    el.dispatchEvent(new view.Event("change", { bubbles: true }));
  }
  return "true";
}"""

PUT_WORDS = (
    """(marker, words) => {
  const el = ("""
    + FIND
    + """)(`[data-atlas-field="${marker}"]`);
  return el ? ("""
    + _PUT
    + """)(el, words) : "gone";
}"""
)

PUT_TYPED = (
    """function (words) {
  const el = this;
  const field = el.isContentEditable || el.tagName === "TEXTAREA" || el.tagName === "INPUT";
  return field ? ("""
    + _PUT
    + """)(el, words) : "false";
}"""
)

READ_TOTAL = (
    """() => {
  const names = /\\b(total|amount due|balance due|due today)\\b/i;
  const sub = /\\bsub[- ]?total\\b/i;
  const own = (el) => [...el.childNodes].filter((n) => n.nodeType === Node.TEXT_NODE)
    .map((n) => n.textContent).join(" ");
  let found = "";
  for (const root of ("""
    + _ROOTS
    + """)()) {
    for (const el of root.querySelectorAll("*")) {
      const label = own(el);
      if (!names.test(label) || sub.test(label) || el.getClientRects().length === 0) continue;
      for (let at = el, up = 0; at && up < 4; at = at.parentElement, up += 1) {
        const line = (at.innerText || "").replace(/\\s+/g, " ").trim();
        if (line.length > 120) break;
        if (/\\d/.test(line)) {
          found = line;
          break;
        }
      }
    }
  }
  return found;
}"""
)


READ_FIELDS = (
    """(id) => {
  const roots = ("""
    + _ROOTS
    + """)();
  const el = roots.map((root) => root.querySelector(`[data-atlas-button="${id}"]`))
    .find((found) => found !== null) || null;
  return JSON.stringify({
    button: el !== null,
    says: el ? """
    + _SAYS
    + """[0] || "" : "",
    total: ("""
    + READ_TOTAL
    + """)(),
    fields: roots.flatMap((root) => [...root.querySelectorAll(`[data-atlas-field^="${id}-"]`)])
      .map((el) => ({
        marker: el.getAttribute("data-atlas-field"),
        value: el.isContentEditable ? el.innerText : el.value,
      })),
  });
}"""
)


def sends(label: str) -> bool:
    """Whether a button reading `label` would send, post, pay or change something for others."""
    return _SENDS.search(label) is not None


def pressed_key(keys: str) -> str:
    """What pressing `keys` presses on the focused element, read as browser-use's SendKeysEvent
    reads them: "enter", "space" or "other"."""
    main = keys.rsplit("+", 1)[-1].strip().lower() if keys != "+" else "+"
    if "\n" in keys or "\r" in keys or main in _ENTER_KEYS:
        return "enter"
    if " " in keys or main in _SPACE_KEYS:
        return "space"
    return "other"


def typed_key(text: str) -> str:
    """What typing `text` key by key presses, as `pressed_key` answers: browser-use types a line
    break as Enter."""
    if "\n" in text or "\r" in text:
        return "enter"
    return "space" if " " in text else "other"


def labels_in(found: str) -> list[str]:
    return [str(each) for each in cast(list[object], json.loads(found))]


def pressed_send(found: str) -> tuple[int, str] | None:
    """Of the controls `PRESSES` found an input presses, the first that reads as sending
    (`sends`): its place among them and what it says; None when none does. Raises MustPropose
    when `PRESSES` couldn't see them (focus in a frame from another site)."""
    pressed = cast(list[list[object]] | None, json.loads(found))
    if pressed is None:
        raise MustPropose(_UNSEEN)
    for index, says in enumerate(pressed):
        for each in says:
            if sends(str(each)):
                return index, str(each)
    return None


def refuse_send(found: str, doing: str) -> None:
    """Refuse `doing` (as "Clicking", "Pressing Enter") when a control it presses, as `PRESSES`
    found them, reads as sending: the user approves a website send on its card first."""
    pressed = pressed_send(found)
    if pressed is not None:
        raise MustPropose(
            f"{doing} would press {pressed[1]}, which sends or changes something for someone "
            "else: propose it with ProposeElementClick, so the user approves it first."
        )


@dataclass
class Field:
    label: str
    value: str
    marker: str
    one_line: bool = False


@dataclass
class ParkedPage:
    parked_id: str
    target_id: str
    url: str
    title: str
    button: str
    fields: list[Field]
    parked_at: float
    total: str = ""


def recorded_fields(found: str) -> list[Field]:
    return [Field(**each) for each in json.loads(found)]


class Reloaded(Exception):
    """The parked page lost its marks: it reloaded or went elsewhere."""


def what_changed(page: ParkedPage, found: str) -> str | None:
    """How the page no longer matches the card, in words: its button or its total line saying
    something else ("the button no longer says what the card shows"), or the first parked field
    that differs ("Message no longer says what the card shows"); None when all still match.
    Raises Reloaded when the button's mark is gone."""
    now = json.loads(found)
    if not now["button"]:
        raise Reloaded
    if _words(now["says"]) != _words(page.button):
        return "the button no longer says what the card shows"
    if page.total and _words(now["total"]) != _words(page.total):
        return "the total no longer says what the card shows"
    values = {each["marker"]: each["value"] for each in now["fields"]}
    for each in page.fields:
        if each.marker not in values:
            return f"{each.label} isn't on it any more"
        if values[each.marker] != each.value:
            return f"{each.label} no longer says what the card shows"
    return None


def _words(said: str) -> str:
    return " ".join(said.split())
