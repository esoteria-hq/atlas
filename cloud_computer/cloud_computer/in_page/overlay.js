function _cleanLabel(raw, maxLen) {
  const text = String(raw || "").replace(/\s+/g, " ").trim();
  if (!text) return "";
  return text.length > maxLen ? `${text.slice(0, maxLen - 3).trimEnd()}...` : text;
}

function _accessibleLabel(el, maxLen) {
  const aria = _cleanLabel(el.getAttribute("aria-label"), maxLen);
  if (aria) return aria;
  const labelledBy = (el.getAttribute("aria-labelledby") || "").trim();
  if (labelledBy) {
    const root = el.getRootNode();
    const parts = labelledBy
      .split(/\s+/)
      .map((id) => (root && typeof root.getElementById === "function" ? root.getElementById(id) : null))
      .filter(Boolean)
      .map((node) => (node.innerText || node.textContent || "").trim())
      .filter(Boolean);
    const joined = _cleanLabel(parts.join(" "), maxLen);
    if (joined) return joined;
  }
  const heading = el.querySelector("h1, h2, h3, [role='heading']");
  if (heading && heading.checkVisibility({ opacityProperty: true, visibilityProperty: true })) {
    const headingText = _cleanLabel(heading.innerText || heading.textContent, maxLen);
    if (headingText) return headingText;
  }
  const title = _cleanLabel(el.getAttribute("title") || el.getAttribute("alt"), maxLen);
  if (title) return title;
  return _cleanLabel(el.value || el.innerText || el.textContent, maxLen);
}

function _visibleControls(container) {
  const selector = 'button, a[href], [role="button"], [role="link"], input[type="button"], input[type="submit"]';
  const labels = [];
  const seen = new Set();
  for (const el of container.querySelectorAll(selector)) {
    if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
    const label = _accessibleLabel(el, 40);
    if (!label || seen.has(label)) continue;
    seen.add(label);
    labels.push(label);
    if (labels.length >= 4) break;
  }
  return labels;
}

function _looksLikeBackdrop(el, view) {
  const style = view.getComputedStyle(el);
  if (style.position !== "fixed" && style.position !== "absolute") return false;
  const box = el.getBoundingClientRect();
  return box.width >= view.innerWidth * 0.6 && box.height >= view.innerHeight * 0.6;
}

function _roleOf(el) {
  const role = (el.getAttribute("role") || "").trim();
  if (role) return role;
  if (el.tagName === "A") return "link";
  if (el.tagName === "BUTTON") return "button";
  if (el.tagName === "DIALOG") return "dialog";
  return el.tagName.toLowerCase();
}

function coveringOverlay() {
  if (window !== window.top) return "";
  if (!this.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return "";
  const box = this.getBoundingClientRect();
  const x = box.left + box.width / 2;
  const y = box.top + box.height / 2;
  if (!box.width || !box.height || x < 0 || y < 0 || x > innerWidth || y > innerHeight) return "";

  let endpoint = this;
  let hit = null;
  while (endpoint) {
    const root = endpoint.getRootNode();
    if (root.mode === "closed" || typeof root.elementFromPoint !== "function") return "";
    const found = root.elementFromPoint(x, y);
    if (!found) return "";
    if (!endpoint.contains(found)) {
      hit = found;
      break;
    }
    endpoint = root.host;
  }
  if (!hit) return "";

  const view = hit.ownerDocument.defaultView || window;
  let dialog = hit.closest('dialog, [role="dialog"], [role="alertdialog"], [aria-modal="true"]');
  if (!dialog && _looksLikeBackdrop(hit, view)) {
    dialog = [...document.querySelectorAll('dialog[open], [role="dialog"], [role="alertdialog"], [aria-modal="true"]')]
      .reverse()
      .find((el) => el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) || null;
  }
  if (dialog) {
    return JSON.stringify({
      kind: "dialog",
      role: "dialog",
      label: _accessibleLabel(dialog, 80),
      controls: _visibleControls(dialog),
    });
  }

  const isInteractive = hit.matches('a, button, input, select, textarea, [role="button"], [role="link"]');
  if (!isInteractive) {
    let container = hit;
    let cursor = hit;
    while (cursor && cursor !== document.body && cursor !== document.documentElement) {
      const style = view.getComputedStyle(cursor);
      if (style.position === "fixed" || style.position === "sticky") {
        container = cursor;
        break;
      }
      cursor = cursor.parentElement;
    }
    const controls = _visibleControls(container);
    const label = _accessibleLabel(container, 80);
    if (controls.length > 0 || _looksLikeBackdrop(container, view)) {
      return JSON.stringify({
        kind: "overlay",
        role: _roleOf(container),
        label,
        controls,
      });
    }
  }

  return JSON.stringify({
    kind: "element",
    role: _roleOf(hit),
    label: _accessibleLabel(hit, 80),
    controls: [],
  });
}
