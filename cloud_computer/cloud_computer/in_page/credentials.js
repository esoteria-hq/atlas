function credentialScan(own) {
  let ownFilled = false;
  function check(root, frames, empty) {
    for (const node of root.querySelectorAll('*')) {
      if (node.shadowRoot && check(node.shadowRoot, frames, empty)) return true;
      if (frames === 'readable' && node.tagName === 'IFRAME') {
        // Only the frames the page can read; another site's is the frame inspection's to check.
        let inner = null;
        try { inner = node.contentDocument; } catch (_) { /* cross-origin frame */ }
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
      if (!node.matches(controls)) continue;
      if (node.matches(nonInput) && !node.hasAttribute('data-secret')) continue;
      if (protectedField(node) && (empty
        ? (node.getClientRects().length || String(node.value || '').length)
        : String(node.value || node.textContent || '').length)) {
        if (!empty && own.includes(node)) { ownFilled = true; continue; }
        return true;
      }
    }
    return false;
  }
  return {check, ownFilled: () => ownFilled};
}

// A document still `loading` may hold fields the parser hasn't reached; a parsed one has them all.
function frameCheck(...own) {
  const scan = credentialScan(own);
  if (scan.check(document, false, false)) return 'yes';
  if (document.readyState === 'loading') return 'loading';
  return scan.ownFilled() ? 'own' : 'no';
}

function signInShown() {
  return credentialScan([]).check(document, 'readable', true) ? 'yes' : 'no';
}

function focusedSensitive() {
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
  return sensitiveElement.call(element);
}

function closedRootCheck() {
  function check(root) {
    let verdict = 'no';
    for (const node of root.querySelectorAll('*')) {
      if (node.shadowRoot) {
        const nested = check(node.shadowRoot);
        if (nested === 'yes') return 'yes';
        if (nested === 'unknown') verdict = 'unknown';
      }
      if (!node.matches(controls)) continue;
      if (node.matches(nonInput) && !node.hasAttribute('data-secret')) continue;
      if (!String(node.value || node.textContent || '').length) continue;
      if (protectedField(node)) return 'yes';
      if (!fieldName(node) && node.type !== 'search' && node.getAttribute('role') !== 'searchbox')
        verdict = 'unknown';
    }
    return verdict;
  }
  return check(this);
}

function shownText() {
  const documents = [document];
  for (let i = 0; i < documents.length && documents.length < 64; i++)
    for (const frame of documents[i].querySelectorAll('iframe, frame')) {
      try { if (frame.contentDocument) documents.push(frame.contentDocument); } catch (_) { /* cross-origin frame */ }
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
  return {all: texts.join('\n'), whole};
}

// As short a value turns up inside other words and numbers by chance.
function foundOnlyWhole(value) {
  return value.length < 4;
}

function writtenOut(value) {
  const coded = encodeURIComponent(value);
  return [value, coded, coded.replace(/%20/g, '+')];
}

function groupedDigits(value) {
  const digits = /^[\d\s-]+$/.test(value) ? value.replace(/\D/g, '') : '';
  return digits.length >= 4
    ? new RegExp('(?<!\\d)' + [...digits].join('[\\s\\u00a0-]?') + '(?!\\d)') : null;
}

function shows(values) {
  const {all, whole} = shownText();
  return values.some((value) => {
    if (whole.includes(value.trim())) return true;
    if (foundOnlyWhole(value)) return false;
    if (writtenOut(value).some((form) => all.includes(form))) return true;
    const grouped = groupedDigits(value);
    return grouped !== null && grouped.test(all);
  }) ? 'yes' : 'no';
}
