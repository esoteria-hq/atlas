function says(el) {
  return [el.getAttribute("aria-label"),
    ...(el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean)
      .map((id) => el.getRootNode().getElementById(id)).filter(Boolean).map((e) => e.innerText),
    el.getAttribute("title"), el.innerText, el.value]
    .filter((said) => typeof said === "string" && said.trim()).map((said) => said.trim());
}

function up(e) {
  return e.parentElement || (e.parentNode && e.parentNode.host)
    || (e.parentNode === e.ownerDocument && (e.ownerDocument.defaultView || {}).frameElement)
    || null;
}

function focusedIn(el) {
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
}

function formOf(el) {
  if (el.form) return el.form;
  for (let e = el; e; e = up(e)) if (e.tagName === "FORM") return e;
  return null;
}

// Enter in a one-line field clicks its form's default button: the browser's implicit submission.
function pressedBy(el, key) {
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
  const form = formOf(el);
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
}

function markButton(id) {
  const el = this;
  el.setAttribute("data-atlas-button", id);
  return says(el)[0] || "";
}

function labels() {
  return JSON.stringify(says(this));
}

function presses(key) {
  const target = key ? focusedIn(this) : this;
  const pressed = pressedBy(target, key);
  return JSON.stringify(pressed && pressed.map((el) => says(el)));
}

function markPressed(key, index, id) {
  const target = key ? focusedIn(this) : this;
  const el = (pressedBy(target, key) || [])[Number(index)];
  return el ? markButton.call(el, id) : "";
}

function everyRoot() {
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
}

function findAnywhere(selector) {
  for (const root of everyRoot()) {
    const el = root.querySelector(selector);
    if (el) return el;
  }
  return null;
}

function recordFields(id) {
  const button = findAnywhere(`[data-atlas-button="${id}"]`);
  const scope = (button && formOf(button)) || document;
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
  const roots = everyRoot().filter((root) => root !== scope && inside(root));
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
}

// The native value setter, which frameworks watching a field read; never key presses (Enter).
function put(el, words) {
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
}

function putWords(marker, words) {
  const el = findAnywhere(`[data-atlas-field="${marker}"]`);
  return el ? put(el, words) : "gone";
}

function putTyped(words) {
  const el = this;
  const field = el.isContentEditable || el.tagName === "TEXTAREA" || el.tagName === "INPUT";
  return field ? put(el, words) : "false";
}

function readTotal() {
  const names = /\b(total|amount due|balance due|due today)\b/i;
  const sub = /\bsub[- ]?total\b/i;
  const own = (el) => [...el.childNodes].filter((n) => n.nodeType === Node.TEXT_NODE)
    .map((n) => n.textContent).join(" ");
  let found = "";
  for (const root of everyRoot()) {
    for (const el of root.querySelectorAll("*")) {
      const label = own(el);
      if (!names.test(label) || sub.test(label) || el.getClientRects().length === 0) continue;
      for (let at = el, up = 0; at && up < 4; at = at.parentElement, up += 1) {
        const line = (at.innerText || "").replace(/\s+/g, " ").trim();
        if (line.length > 120) break;
        if (/\d/.test(line)) {
          found = line;
          break;
        }
      }
    }
  }
  return found;
}

function readFields(id) {
  const roots = everyRoot();
  const el = roots.map((root) => root.querySelector(`[data-atlas-button="${id}"]`))
    .find((found) => found !== null) || null;
  return JSON.stringify({
    button: el !== null,
    says: el ? says(el)[0] || "" : "",
    total: readTotal(),
    fields: roots.flatMap((root) => [...root.querySelectorAll(`[data-atlas-field^="${id}-"]`)])
      .map((el) => ({
        marker: el.getAttribute("data-atlas-field"),
        value: el.isContentEditable ? el.innerText : el.value,
      })),
  });
}
