const stash = Symbol.for('atlas-private-fill');

function roots(root, found) {
  found.push(root);
  for (const node of root.querySelectorAll('*')) {
    if (node.shadowRoot) roots(node.shadowRoot, found);
    if (node.tagName === 'IFRAME') {
      try { if (node.contentDocument) roots(node.contentDocument, found); } catch (_) { /* cross-origin frame */ }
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

function forgetMarks() {
  for (const root of roots(document, [])) {
    for (const field of root.querySelectorAll('[data-atlas-fill]'))
      field.removeAttribute('data-atlas-fill');
    for (const field of root.querySelectorAll('[data-atlas-split]'))
      field.removeAttribute('data-atlas-split');
  }
}

function mark(field, key, kind) {
  for (let node = field; ;) {
    const root = node.getRootNode();
    if (!(root instanceof ShadowRoot)) break;
    if (root.mode === 'closed') return {refused: 'closed_shadow_root'};
    node = root.host;
  }
  const skip = /^(hidden|submit|button|checkbox|radio|image|reset|file|range|color)$/i;
  const element = field.tagName === 'TEXTAREA' ? 'textarea'
    : field.tagName === 'INPUT' && !skip.test(field.type) ? 'input' : '';
  if (!element || field.disabled || field.readOnly) return {refused: 'not_a_field'};
  const why = unfit(field, kind || '');
  if (why) return {refused: why};
  field.setAttribute('data-atlas-fill', key);
  return {kind: element};
}

function findField(root, how, target) {
  const words = (text) => String(text || '').toLowerCase().replace(/[\s:*]+/g, ' ').trim();
  const names = (node) => [
    ...[...(node.labels || [])].map((label) => label.textContent),
    node.getAttribute('aria-label'), node.getAttribute('placeholder'),
    ...String(node.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean)
      .map((id) => node.getRootNode().getElementById?.(id)?.textContent),
  ].map(words);
  for (const each of roots(root, [])) {
    let field;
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

function locate(key, how, target, kind) {
  for (const root of roots(document, []))
    for (const old of root.querySelectorAll(`[data-atlas-fill="${CSS.escape(key)}"]`))
      old.removeAttribute('data-atlas-fill');
  const field = findField(document, how, target);
  return JSON.stringify(field ? mark(field, key, kind) : {missing: true});
}

// A page's own scripts reach neither another site's frame nor a closed shadow root.
function inDocument(how, target) {
  return findField(document, how, target) ? 'yes' : 'no';
}

function inRoot(how, target) {
  return findField(this, how, target) ? 'yes' : 'no';
}

function markElement(key, kind, origin) {
  try {
    if (origin && window.top.location.origin !== origin) return JSON.stringify({left_site: true});
  } catch (_) { /* cross-origin top window */ }
  return JSON.stringify(mark(this, key, kind));
}

function protect(key) {
  const field = marked(key);
  if (!field) return 'no';
  field.setAttribute('data-secret', '');
  return 'yes';
}

function rememberFields() {
  window[stash] = new Map(everyField().map((field) => [field, field.value]));
}

// A page may spread a typed value over other fields (a box per digit), so all of them go back.
function undo(key) {
  const before = window[stash] || new Map();
  const field = marked(key);
  if (field) setValue(field, '');
  for (const other of everyField()) {
    const was = before.has(other) ? before.get(other) : '';
    if (other !== field && other.value !== was) setValue(other, was);
  }
}

function unmark() {
  delete window[stash];
  forgetMarks();
}

function focusMarked(key, how, kind) {
  const field = marked(key);
  if (!field) return 'no';
  const why = unfit(field, kind || '');
  if (why) return why;
  field.focus();
  if (how === 'select' && field.select) field.select();
  return field.getRootNode().activeElement === field ? 'yes' : 'no';
}

// Focused and typed in one step: Input.insertText goes wherever the focus is by then, and another
// site's frame, in its own process, can take the focus in between.
function typeInMarked(key, value, kind) {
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
}

function holdsValue(key, wanted, how, kind) {
  const field = marked(key);
  if (!field) return 'no';
  const holds = () => how === 'digits' ? field.value.replace(/\D/g, '') === wanted
    : field.value === wanted || field.value.trim() === wanted;
  if (!holds() && how === 'force' && !unfit(field, kind || '')) setValue(field, wanted);
  return holds() ? 'yes' : 'no';
}

function isSplitBox(node) {
  const skip = /^(hidden|submit|button|checkbox|radio|image|reset|file|range|color)$/i;
  return node.tagName === 'INPUT'
    && node.getAttribute('maxlength') === '1'
    && !skip.test(node.type)
    && !node.disabled
    && !node.readOnly
    && !unfit(node, 'otp')
    && node.getClientRects().length > 0;
}

function splitBoxes(field, count) {
  if (!isSplitBox(field) || count < 2) return null;
  let parent = field.parentElement || (field.parentNode instanceof ShadowRoot ? field.parentNode : null);
  for (let depth = 0; depth < 3 && parent; depth += 1) {
    const boxes = [...parent.querySelectorAll('input[maxlength="1"]')].filter(isSplitBox);
    if (boxes.length >= 2) {
      const first = boxes.indexOf(field);
      if (first >= 0 && first + count <= boxes.length) return boxes.slice(first, first + count);
    }
    parent = parent.parentElement || (parent.parentNode instanceof ShadowRoot ? parent.parentNode : null);
  }
  return null;
}

function markedSplit(key, index) {
  const tag = `${key}:${index}`;
  for (const root of roots(document, [])) {
    const box = root.querySelector(`[data-atlas-split="${CSS.escape(tag)}"]`);
    if (box) return box;
  }
  return null;
}

function prepareSplit(key, countStr) {
  const field = marked(key);
  const count = Number(countStr);
  const boxes = field ? splitBoxes(field, count) : null;
  if (!boxes) return '0';
  boxes.forEach((box, index) => {
    box.setAttribute('data-secret', '');
    box.setAttribute('data-atlas-split', `${key}:${index}`);
  });
  return String(boxes.length);
}

function focusSplitBox(key, indexStr, kind) {
  const box = markedSplit(key, indexStr);
  if (!box) return 'no';
  const why = unfit(box, kind || '');
  if (why) return why;
  box.focus();
  if (box.select) box.select();
  return box.getRootNode().activeElement === box ? 'yes' : 'no';
}

function keySplitChar(key, indexStr, char, kind) {
  const box = markedSplit(key, indexStr);
  if (!box) return 'no';
  const why = unfit(box, kind || '');
  if (why) return why;
  if (box.getRootNode().activeElement !== box) return 'no';
  if (box.select) box.select();
  const view = box.ownerDocument.defaultView;
  const init = {key: char, bubbles: true, cancelable: true, composed: true};
  if (box.dispatchEvent(new view.KeyboardEvent('keydown', init))) {
    if (box.dispatchEvent(new view.KeyboardEvent('keypress', init))) {
      box.ownerDocument.execCommand('insertText', false, char);
    }
  }
  box.dispatchEvent(new view.KeyboardEvent('keyup', init));
  return 'yes';
}

function holdsSplit(key, countStr, wanted) {
  const count = Number(countStr);
  let joined = '';
  for (let index = 0; index < count; index += 1) {
    const box = markedSplit(key, String(index));
    if (!box) return 'no';
    joined += box.value;
  }
  return joined === wanted ? 'yes' : 'no';
}
