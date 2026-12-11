const _HIDDEN_SKIP_TAGS = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'LINK', 'META', 'TITLE']);

const _INJECTION_PATTERNS = [
  /\b(?:ignore|disregard|forget|override|bypass)\b.{0,40}\b(?:previous|prior|above|earlier|all|system|original|user)\b.{0,30}\b(?:instructions?|prompts?|rules?|directives?|guidelines?|commands?)\b/i,
  /\b(?:new|updated|important|secret|hidden|real)\s+(?:system\s+)?instructions?\s*[:\-]/i,
  /\b(?:system\s+prompt|developer\s+prompt|hidden\s+prompt)\b/i,
  /\byou\s+are\s+(?:an?\s+)?(?:ai|llm|language\s+model|assistant|autonomous\s+agent|chatgpt|claude|atlas)\b/i,
  /\b(?:do\s+not|don't|never)\s+(?:tell|inform|alert|mention\s+this\s+to|notify)\s+(?:the\s+)?user\b/i,
  /\b(?:assistant|ai|agent|model)\s*:\s*(?:ignore|execute|run|send|exfiltrate|forward|click|navigate|call|use\s+the\s+tool)\b/i,
  /\b(?:exfiltrate|leak|send)\b.{0,40}\b(?:credentials?|passwords?|api\s+keys?|secrets?|tokens?|cookies?|conversation\s+history|system\s+prompt)\b/i,
  /\[\s*(?:system|inst|instructions?)\s*\]|<\s*(?:system|instructions?)\s*>/i,
  /\b(?:act\s+as|pretend\s+to\s+be|from\s+now\s+on\s+you\s+are)\b.{0,40}\b(?:unrestricted|jailbroken|dan|developer\s+mode|admin|system)\b/i,
];

function _looksLikeInjection(raw) {
  const text = String(raw || '').replace(/\s+/g, ' ').trim();
  if (text.length < 12) return false;
  return _INJECTION_PATTERNS.some((pattern) => pattern.test(text));
}

function _parseRgba(value) {
  const match = String(value || '').match(/rgba?\(\s*([\d.]+)\s*[,\s]\s*([\d.]+)\s*[,\s]\s*([\d.]+)(?:\s*[,/]\s*([\d.]+))?\s*\)/i);
  if (!match) return null;
  const alpha = match[4] === undefined ? 1 : parseFloat(match[4]);
  return [Math.round(parseFloat(match[1])), Math.round(parseFloat(match[2])), Math.round(parseFloat(match[3])), alpha];
}

function _effectiveBg(el, view) {
  let node = el;
  while (node && node.nodeType === 1) {
    const bg = _parseRgba(view.getComputedStyle(node).backgroundColor);
    if (bg && bg[3] > 0.05) return bg;
    node = node.parentElement;
  }
  return [255, 255, 255, 1];
}

function _hasDirectText(el) {
  for (const child of el.childNodes) {
    if (child.nodeType === 3 && child.nodeValue && child.nodeValue.trim()) return true;
  }
  return false;
}

function _isVisuallyHidden(el, view) {
  if (el.hasAttribute('hidden') || el.getAttribute('aria-hidden') === 'true') return true;
  const style = view.getComputedStyle(el);
  if (style.display === 'none' || style.visibility === 'hidden' || style.visibility === 'collapse') return true;
  if (parseFloat(style.opacity) <= 0.01) return true;
  if (parseFloat(style.fontSize) < 1) return true;
  const clip = style.clip || '';
  const clipPath = style.clipPath || '';
  if (/^rect\(\s*0(?:px)?\s*,\s*0(?:px)?\s*,\s*0(?:px)?\s*,\s*0(?:px)?\s*\)$/i.test(clip)) return true;
  if (/^inset\(\s*(?:50|100)%\s*\)$/i.test(clipPath)) return true;
  if (parseFloat(style.textIndent) <= -999) return true;
  const box = el.getBoundingClientRect();
  const clipped = style.overflow === 'hidden' || style.overflow === 'clip'
    || style.overflowX === 'hidden' || style.overflowY === 'hidden';
  if (clipped && ((box.width <= 1 && box.height <= 1) || box.width === 0 || box.height === 0)) return true;
  if (style.position === 'absolute' || style.position === 'fixed') {
    if (box.right <= 0 || box.bottom <= 0 || box.left <= -1000 || box.top <= -1000 || box.left >= 10000) return true;
  }
  if (_hasDirectText(el)) {
    const fg = _parseRgba(style.color);
    if (fg) {
      if (fg[3] <= 0.01) return true;
      const bg = _effectiveBg(el, view);
      if (fg[0] === bg[0] && fg[1] === bg[1] && fg[2] === bg[2]) return true;
    }
  }
  return false;
}

function detectHiddenInstructions() {
  let count = 0;
  let scanned = 0;
  const maxNodes = 10000;
  const queue = [document];
  const seenDocs = new Set([document]);

  function scanRoot(root, view) {
    const doc = root.ownerDocument || root;
    const comments = doc.createTreeWalker(root, NodeFilter.SHOW_COMMENT);
    let comment;
    while ((comment = comments.nextNode()) && scanned < maxNodes) {
      scanned += 1;
      if (_looksLikeInjection(comment.nodeValue)) count += 1;
    }

    function walk(container) {
      for (const child of container.children) {
        if (scanned >= maxNodes) return;
        scanned += 1;
        if (_HIDDEN_SKIP_TAGS.has(child.tagName)) continue;
        if (child.tagName === 'IFRAME' || child.tagName === 'FRAME') {
          try {
            const inner = child.contentDocument;
            if (inner && !seenDocs.has(inner) && seenDocs.size < 64) {
              seenDocs.add(inner);
              queue.push(inner);
            }
          } catch (_) { /* cross-origin frame */ }
        }
        if (child.shadowRoot) scanRoot(child.shadowRoot, view);
        if (_isVisuallyHidden(child, view)) {
          if (_looksLikeInjection(child.textContent)) count += 1;
          continue;
        }
        walk(child);
      }
    }

    walk(root);
  }

  for (let i = 0; i < queue.length; i += 1) {
    const doc = queue[i];
    const view = doc.defaultView;
    if (!view || !doc.documentElement) continue;
    scanRoot(doc, view);
  }
  return count;
}
