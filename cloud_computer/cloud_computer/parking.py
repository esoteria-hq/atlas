"""A send on a website waits for the rep's yes
(docs/adr/2026-10-10-a-browser-send-is-parked-until-the-rep-approves.md).

Atlas fills the page, then parks it instead of clicking its send button: the button and every
text field around it (its form, or the page) are marked in the page, their words recorded with a
picture, and Atlas carries on in a fresh tab while the parked one is left alone. On Approve the
rep's edits are typed in, every recorded field must hold exactly the card's words, and only then
is the button clicked. A page that changed meanwhile is not sent; one that reloaded or closed has
expired. A plain click, pixel click, key press or typed line break that would press a button
reading like a send (`sends`, over what `PRESSES` reads of each control the input presses) is
refused, and the browser's evidence of the target says so (`sends`), so the engine brings that
input's card instead of making it. A key whose target sits in a frame from another site, which
can't be read, is refused too. A safety net, since code can't always tell which click reaches a
person: a control that says nothing in words (a canvas, a bare picture) is not caught.

The page's parts are read through open shadow roots and frames from the same site, as one page.
"""

import json
import re
from dataclasses import dataclass
from typing import cast

from cloud_computer.browser_errors import MustPropose

# What a button that sends, posts, pays, books or changes something for others says. A word
# counts anywhere in a label; a verb that is also a common noun ("Address book", "Pull request")
# only when it starts a line of the label, as a command does; a phrase as written. "Check out"
# counts only as a whole command ("Check out", "Proceed to check out"), not as an invitation
# to read ("Check out our blog"). A word that is also a noun still counts ("Book details"):
# a needless card is cheaper than a booking nobody approved.
# A commitment the user makes counts too; which labels pass and why: the ADR's Since (2026-10-29).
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

# What an element (`el`) says, as a button's label: its accessible label, its tooltip, its text and
# its value, every one of them, so a send button can't hide behind an icon.
_SAYS = """[el.getAttribute("aria-label"),
    ...(el.getAttribute("aria-labelledby") || "").split(/\\s+/).filter(Boolean)
      .map((id) => el.getRootNode().getElementById(id)).filter(Boolean).map((e) => e.innerText),
    el.getAttribute("title"), el.innerText, el.value]
    .filter((said) => typeof said === "string" && said.trim()).map((said) => said.trim())"""

# The element holding `e`: its parent, else its shadow root's host, else, at the top of a frame's
# document, the frame's element in the page around it; null at the top of the page.
_UP = """(e) => e.parentElement || (e.parentNode && e.parentNode.host)
  || (e.parentNode === e.ownerDocument && (e.ownerDocument.defaultView || {}).frameElement)
  || null"""

# The element keys pressed on `el` go to: down through the focused element of an open shadow root
# or of a frame from the same site; undefined when focus is in a frame from another site.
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

# The form `el` belongs to, through shadow roots and frames from the same site; null for none.
_FORM_OF = (
    """(el) => {
  if (el.form) return el.form;
  for (let e = el; e; e = ("""
    + _UP
    + """)(e)) if (e.tagName === "FORM") return e;
  return null;
}"""
)

# The controls an input on `el` presses, as elements; null when that can't be seen. A click (no
# `key`) presses the button or link `el` is in, else `el` itself; a field one types or chooses in,
# a click only focuses. A `key` ("enter", "space" or "other", `pressed_key`) presses: a focused
# control itself, with Enter or Space. With Enter on a field: a one-line field's form's default
# button (what the browser clicks on Enter there), any control of the form a box that holds lines
# or edits text sits in (where the page's own script decides what Enter does, as a chat box
# sends), and, outside any form, the controls nearest the field: those of the closest element
# around it that holds any, as a chat box's Send sits beside it while a document editor's nearest
# are its toolbar's. Focus in a frame from another site (undefined) can't be seen.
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

# Run on the button (`this`): mark it as the parked page's, and answer what it says.
MARK_BUTTON = (
    """function (id) {
  const el = this;
  el.setAttribute("data-atlas-button", id);
  return """
    + _SAYS
    + """[0] || "";
}"""
)

# Run on any element (`this`): everything it says, as a JSON list, for `sends`.
LABELS = (
    """function () {
  const el = this;
  return JSON.stringify("""
    + _SAYS
    + """);
}"""
)

# Run on an input's target (`this`; for a `key`, where keys go from it, `_FOCUSED_IN`): what each
# control the input presses says, as a JSON list of lists (null when that can't be seen), for
# `pressed_send`.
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

# Run on an input's target as `PRESSES` is: mark the control at `index` of those the input
# presses as the parked page's button, and answer what it says ("" when there is none now).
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

# The page's document and, inside it, every open shadow root and frame document from the same
# site, in page order.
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

# Run in the page: the first element anywhere in it (`_ROOTS`) matching `selector`, else null.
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

# Run in the page: mark and read every text field around the parked button (its form, or the
# page), in page order, each with the label the rep sees beside it.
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

# Put `words` in field `el` as words, never as key presses, so a line break is never an Enter that
# sends the page before Atlas checks it. Input and textarea take the value through their own
# setter (as a framework watching them reads it); an editable box takes it as inserted text.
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

# Run in the page: put the rep's words in one parked field (`_PUT`). "true", or "gone" when the
# field isn't on the page any more.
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

# Run on a field (`this`): put the words Atlas was typing in it (`_PUT`), so the line break that
# would have sent them is never pressed. "true", or "false" when it isn't a field.
PUT_TYPED = (
    """function (words) {
  const el = this;
  const field = el.isContentEditable || el.tagName === "TEXTAREA" || el.tagName === "INPUT";
  return field ? ("""
    + _PUT
    + """)(el, words) : "false";
}"""
)

# Run in the page: the words of the last line shown that names its total ("Total due today
# $1,296.00"), which follows any subtotal; "" when none does. A line is the closest element
# around the total's label that also holds a figure.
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


# Run in the page: the parked fields' words now, whether the button is still there, what it says
# (as `MARK_BUTTON` read it), and the page's total line (`READ_TOTAL`).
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
    reads them (one key, a `+`-joined combination, or words typed key by key, where a line break
    is Enter): "enter" when any of it is Enter, with or without modifiers; else "space" when any
    of it is Space; else "other". The `key` `PRESSES` takes."""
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
    """What `LABELS` found an element says."""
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
    # An input, which holds one line: a line break in it is refused.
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
    # The page's total line as parked; "" when it named none, so nothing is compared.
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
