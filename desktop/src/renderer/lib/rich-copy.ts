// Dual-MIME clipboard helpers: GFM-to-HTML serialization, sanitized selection capture, and
// resilient clipboard writes with plain-text fallbacks.
import { attempt } from "./attempt";
import { fenceAfter } from "./fences";

export interface RichClipboardContent {
  text: string;
  html: string;
}

const SAFE_URL = /^(?:https?:\/\/|mailto:)/i;
const HEADING = /^ {0,3}(#{1,6})(?:\s+(.*?))?\s*$/;
const HORIZONTAL_RULE = /^ {0,3}([-*_])(?:\s*\1){2,}\s*$/;
const BLOCKQUOTE = /^ {0,3}>\s?(.*)$/;
const UNORDERED_ITEM = /^ {0,3}[-*+]\s+(.*)$/;
const ORDERED_ITEM = /^ {0,3}\d+[.)]\s+(.*)$/;
const TABLE_CELL_SEP = /^:?-{1,}:?$/;
const ESCAPABLE = /^\\([\\`*_{}[\]()#+\-.!~|<>'"&])/;
const WORD_CHAR = /[A-Za-z0-9]/;
const CHROME_SELECTOR = "script, style, button, .markdown-copy, [data-copy-ignore]";
const BLOCK_TAGS = new Set([
  "ADDRESS",
  "ARTICLE",
  "ASIDE",
  "BLOCKQUOTE",
  "DIV",
  "H1",
  "H2",
  "H3",
  "H4",
  "H5",
  "H6",
  "LI",
  "OL",
  "P",
  "PRE",
  "SECTION",
  "TABLE",
  "TR",
  "UL",
]);

function escapeHtml(text: string): string {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function safeUrl(raw: string): string | null {
  const trimmed = raw.trim();
  const unwrapped =
    trimmed.startsWith("<") && trimmed.endsWith(">") ? trimmed.slice(1, -1).trim() : trimmed;
  const url = unwrapped.split(/\s+/)[0] ?? "";
  return SAFE_URL.test(url) ? url : null;
}

function findBacktickClose(text: string, from: number, count: number): number {
  let i = from;
  while (i < text.length) {
    if (text[i] === "`") {
      let end = i;
      while (end < text.length && text[end] === "`") end += 1;
      if (end - i === count) return i;
      i = end;
      continue;
    }
    i += 1;
  }
  return -1;
}

function parseLink(
  text: string,
  start: number,
): { label: string; url: string; end: number } | null {
  let i = start + 1;
  let brackets = 1;
  while (i < text.length && brackets > 0) {
    const ch = text[i];
    if (ch === "\\") {
      i += 2;
      continue;
    }
    if (ch === "\n") return null;
    if (ch === "[") brackets += 1;
    else if (ch === "]") brackets -= 1;
    i += 1;
  }
  if (brackets !== 0 || text[i] !== "(") return null;
  const label = text.slice(start + 1, i - 1);

  let j = i + 1;
  let parens = 1;
  while (j < text.length && parens > 0) {
    const ch = text[j];
    if (ch === "\\") {
      j += 2;
      continue;
    }
    if (ch === "\n") return null;
    if (ch === "(") parens += 1;
    else if (ch === ")") parens -= 1;
    j += 1;
  }
  if (parens !== 0) return null;
  return { label, url: text.slice(i + 1, j - 1), end: j };
}

function findDelimClose(text: string, from: number, delim: string, wordBounded: boolean): number {
  let i = from;
  while (i <= text.length - delim.length) {
    if (text[i] === "\\") {
      i += 2;
      continue;
    }
    if (text[i] === "`") {
      let ticks = i;
      while (ticks < text.length && text[ticks] === "`") ticks += 1;
      const close = findBacktickClose(text, ticks, ticks - i);
      if (close !== -1) {
        i = close + (ticks - i);
        continue;
      }
      i = ticks;
      continue;
    }
    if (text.startsWith(delim, i)) {
      if (delim === "**" && text[i + 2] === "*") {
        let runEnd = i + 2;
        while (runEnd < text.length && text[runEnd] === "*") runEnd += 1;
        const closeAt = runEnd - 2;
        if (!/\s/.test(text[i - 1] ?? "")) return closeAt;
      }
      const prev = text[i - 1] ?? "";
      const next = text[i + delim.length] ?? "";
      const singleStarConflict = delim === "*" && (prev === "*" || next === "*");
      const boundaryOk = !wordBounded || !WORD_CHAR.test(next);
      if (prev && !/\s/.test(prev) && !singleStarConflict && boundaryOk) return i;
    }
    i += 1;
  }
  return -1;
}

function renderInline(raw: string, allowLinks = true): string {
  let out = "";
  let i = 0;

  while (i < raw.length) {
    const ch = raw[i] ?? "";

    if (ch === "\\") {
      const escaped = ESCAPABLE.exec(raw.slice(i));
      if (escaped && escaped[1]) {
        out += escapeHtml(escaped[1]);
        i += 2;
        continue;
      }
    }

    if (ch === "`") {
      let end = i;
      while (end < raw.length && raw[end] === "`") end += 1;
      const count = end - i;
      const close = findBacktickClose(raw, end, count);
      if (close !== -1) {
        let inner = raw.slice(end, close);
        if (
          inner.length >= 2 &&
          inner.startsWith(" ") &&
          inner.endsWith(" ") &&
          inner.trim().length > 0
        ) {
          inner = inner.slice(1, -1);
        }
        out += `<code>${escapeHtml(inner)}</code>`;
        i = close + count;
        continue;
      }
      out += raw.slice(i, end);
      i = end;
      continue;
    }

    if (allowLinks && ch === "[") {
      const link = parseLink(raw, i);
      if (link) {
        const renderedLabel = renderInline(link.label, false);
        const safe = safeUrl(link.url);
        out += safe ? `<a href="${escapeHtml(safe)}">${renderedLabel}</a>` : renderedLabel;
        i = link.end;
        continue;
      }
    }

    if (raw.startsWith("~~", i) && raw[i + 2] && !/\s/.test(raw[i + 2] ?? "")) {
      const close = findDelimClose(raw, i + 2, "~~", false);
      if (close !== -1) {
        out += `<del>${renderInline(raw.slice(i + 2, close), allowLinks)}</del>`;
        i = close + 2;
        continue;
      }
    }

    if (raw.startsWith("***", i) && raw[i + 3] && !/\s/.test(raw[i + 3] ?? "")) {
      const close = findDelimClose(raw, i + 3, "***", false);
      if (close !== -1) {
        out += `<strong><em>${renderInline(raw.slice(i + 3, close), allowLinks)}</em></strong>`;
        i = close + 3;
        continue;
      }
    }

    if (raw.startsWith("**", i) && raw[i + 2] && !/\s/.test(raw[i + 2] ?? "")) {
      const close = findDelimClose(raw, i + 2, "**", false);
      if (close !== -1) {
        out += `<strong>${renderInline(raw.slice(i + 2, close), allowLinks)}</strong>`;
        i = close + 2;
        continue;
      }
    }

    if (
      raw.startsWith("__", i) &&
      !WORD_CHAR.test(raw[i - 1] ?? "") &&
      raw[i + 2] &&
      !/\s/.test(raw[i + 2] ?? "")
    ) {
      const close = findDelimClose(raw, i + 2, "__", true);
      if (close !== -1) {
        out += `<strong>${renderInline(raw.slice(i + 2, close), allowLinks)}</strong>`;
        i = close + 2;
        continue;
      }
    }

    if (ch === "*" && raw[i + 1] !== "*" && raw[i + 1] && !/\s/.test(raw[i + 1] ?? "")) {
      const close = findDelimClose(raw, i + 1, "*", false);
      if (close !== -1) {
        out += `<em>${renderInline(raw.slice(i + 1, close), allowLinks)}</em>`;
        i = close + 1;
        continue;
      }
    }

    if (
      ch === "_" &&
      raw[i + 1] !== "_" &&
      !WORD_CHAR.test(raw[i - 1] ?? "") &&
      raw[i + 1] &&
      !/\s/.test(raw[i + 1] ?? "")
    ) {
      const close = findDelimClose(raw, i + 1, "_", true);
      if (close !== -1) {
        out += `<em>${renderInline(raw.slice(i + 1, close), allowLinks)}</em>`;
        i = close + 1;
        continue;
      }
    }

    out += escapeHtml(ch);
    i += 1;
  }

  return out;
}

function splitTableRow(line: string): string[] {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) trimmed = trimmed.slice(1);
  if (trimmed.endsWith("|") && !trimmed.endsWith("\\|")) trimmed = trimmed.slice(0, -1);

  const cells: string[] = [];
  let current = "";
  let i = 0;
  while (i < trimmed.length) {
    if (trimmed[i] === "\\" && trimmed[i + 1] === "|") {
      current += "|";
      i += 2;
      continue;
    }
    if (trimmed[i] === "|") {
      cells.push(current.trim());
      current = "";
      i += 1;
      continue;
    }
    current += trimmed[i] ?? "";
    i += 1;
  }
  cells.push(current.trim());
  return cells;
}

function isTableStart(lines: readonly string[], index: number): boolean {
  const header = lines[index];
  const sep = lines[index + 1];
  if (!header || !sep || !header.includes("|") || !sep.includes("-")) return false;
  const headerCells = splitTableRow(header);
  const sepCells = splitTableRow(sep);
  if (headerCells.length === 0 || sepCells.length !== headerCells.length) return false;
  return sepCells.every((cell) => TABLE_CELL_SEP.test(cell));
}

function startsBlock(lines: readonly string[], index: number): boolean {
  const line = lines[index];
  if (line === undefined || line.trim() === "") return true;
  if (fenceAfter(null, line)[1]) return true;
  if (HEADING.test(line)) return true;
  if (isTableStart(lines, index)) return true;
  if (HORIZONTAL_RULE.test(line)) return true;
  if (BLOCKQUOTE.test(line)) return true;
  if (UNORDERED_ITEM.test(line)) return true;
  if (ORDERED_ITEM.test(line)) return true;
  return false;
}

function renderParagraph(lines: readonly string[]): string {
  let html = "";
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i] ?? "";
    const hardBreak = / {2,}$/.test(line);
    const trimmed = line.trim();
    if (i > 0) html += / {2,}$/.test(lines[i - 1] ?? "") ? "<br>" : " ";
    html += renderInline(trimmed);
    if (hardBreak && i === lines.length - 1) html = html.trimEnd();
  }
  return `<p>${html}</p>`;
}

/** Pure, zero-dependency, XSS-safe converter from GitHub-Flavored Markdown to clean semantic HTML
 * suitable for pasting into Gmail, Google Docs, Notion, and Slack. */
export function markdownToClipboardHtml(markdown: string): string {
  const normalized = markdown.replace(/\r\n?/g, "\n");
  if (normalized.trim() === "") return "";

  const lines = normalized.split("\n");
  const blocks: string[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i] ?? "";
    if (line.trim() === "") {
      i += 1;
      continue;
    }

    const [openedFence, isFence] = fenceAfter(null, line);
    if (isFence && openedFence) {
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length) {
        const nextLine = lines[i] ?? "";
        const [afterFence, closed] = fenceAfter(openedFence, nextLine);
        if (closed && !afterFence) {
          i += 1;
          break;
        }
        codeLines.push(nextLine);
        i += 1;
      }
      blocks.push(`<pre><code>${escapeHtml(codeLines.join("\n"))}</code></pre>`);
      continue;
    }

    const heading = HEADING.exec(line);
    if (heading && heading[1]) {
      const level = heading[1].length;
      const text = (heading[2] ?? "").replace(/\s+#+\s*$/, "").trim();
      blocks.push(`<h${level}>${renderInline(text)}</h${level}>`);
      i += 1;
      continue;
    }

    if (isTableStart(lines, i)) {
      const headers = splitTableRow(line);
      const thead = `<thead><tr>${headers.map((cell) => `<th>${renderInline(cell)}</th>`).join("")}</tr></thead>`;
      i += 2;
      const bodyRows: string[] = [];
      while (i < lines.length) {
        const rowLine = lines[i] ?? "";
        if (rowLine.trim() === "" || !rowLine.includes("|") || fenceAfter(null, rowLine)[1]) break;
        const cells = splitTableRow(rowLine);
        const normalizedCells = headers.map((_, col) => cells[col] ?? "");
        bodyRows.push(
          `<tr>${normalizedCells.map((cell) => `<td>${renderInline(cell)}</td>`).join("")}</tr>`,
        );
        i += 1;
      }
      const tbody = bodyRows.length > 0 ? `<tbody>${bodyRows.join("")}</tbody>` : "";
      blocks.push(`<table>${thead}${tbody}</table>`);
      continue;
    }

    if (HORIZONTAL_RULE.test(line)) {
      blocks.push("<hr>");
      i += 1;
      continue;
    }

    if (BLOCKQUOTE.test(line)) {
      const quoted: string[] = [];
      while (i < lines.length) {
        const match = BLOCKQUOTE.exec(lines[i] ?? "");
        if (!match) break;
        quoted.push(match[1] ?? "");
        i += 1;
      }
      blocks.push(`<blockquote>${markdownToClipboardHtml(quoted.join("\n"))}</blockquote>`);
      continue;
    }

    if (UNORDERED_ITEM.test(line) || ORDERED_ITEM.test(line)) {
      const ordered = ORDERED_ITEM.test(line);
      const pattern = ordered ? ORDERED_ITEM : UNORDERED_ITEM;
      const tag = ordered ? "ol" : "ul";
      const items: string[] = [];
      while (i < lines.length) {
        const match = pattern.exec(lines[i] ?? "");
        if (!match) break;
        items.push(`<li>${renderInline((match[1] ?? "").trim())}</li>`);
        i += 1;
      }
      blocks.push(`<${tag}>${items.join("")}</${tag}>`);
      continue;
    }

    const paraLines: string[] = [line];
    i += 1;
    while (i < lines.length && !startsBlock(lines, i)) {
      paraLines.push(lines[i] ?? "");
      i += 1;
    }
    blocks.push(renderParagraph(paraLines));
  }

  return blocks.join("\n");
}

function sanitizeFragment(root: HTMLElement): void {
  for (const el of root.querySelectorAll("*")) {
    for (const attr of Array.from(el.attributes)) {
      const name = attr.name.toLowerCase();
      if (name.startsWith("on")) {
        el.removeAttribute(attr.name);
        continue;
      }
      if ((name === "href" || name === "src") && !SAFE_URL.test(attr.value.trim())) {
        if (!attr.value.trim().startsWith("#")) el.removeAttribute(attr.name);
      }
    }
  }
}

function extractPlainText(node: Node): string {
  if (node.nodeType === 3) return node.textContent ?? "";
  if (node.nodeType !== 1) return "";
  let out = "";
  for (const child of Array.from(node.childNodes)) {
    out += extractPlainText(child);
  }
  if (BLOCK_TAGS.has(node.nodeName.toUpperCase()) && out && !out.endsWith("\n")) return `${out}\n`;
  return out;
}

/** Extracts the active selection's plain text and sanitized HTML when it lies wholly inside
 * `container`, stripping copy-button and script/style chrome. Returns `null` otherwise. */
export function selectedRichContent(container: HTMLElement | null): RichClipboardContent | null {
  if (!container || typeof window === "undefined" || typeof window.getSelection !== "function") {
    return null;
  }
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed || selection.rangeCount === 0) return null;

  const range = selection.getRangeAt(0);
  if (range.collapsed) return null;
  if (!container.contains(range.commonAncestorContainer)) return null;
  if (
    selection.anchorNode !== null &&
    selection.focusNode !== null &&
    (!container.contains(selection.anchorNode) || !container.contains(selection.focusNode))
  ) {
    return null;
  }

  const holder = container.ownerDocument.createElement("div");
  holder.appendChild(range.cloneContents());
  const chrome = holder.querySelectorAll(CHROME_SELECTOR);
  const strippedChrome = chrome.length > 0;
  for (const node of chrome) node.remove();
  sanitizeFragment(holder);

  const html = holder.innerHTML.trim();
  const rawText = strippedChrome
    ? extractPlainText(holder).trim()
    : selection.toString() || holder.textContent || "";
  if (rawText.trim() === "") return null;

  return { text: rawText, html };
}

async function writeDualMime(text: string, html: string): Promise<boolean> {
  if (
    typeof ClipboardItem === "undefined" ||
    typeof navigator === "undefined" ||
    typeof navigator.clipboard?.write !== "function"
  ) {
    return false;
  }
  const result = await attempt(
    Promise.resolve().then(() => {
      const item = new ClipboardItem({
        "text/html": new Blob([html], { type: "text/html" }),
        "text/plain": new Blob([text], { type: "text/plain" }),
      });
      return navigator.clipboard.write([item]);
    }),
  );
  return result.ok;
}

/** Writes dual-MIME HTML + plain text when `html` is provided and `ClipboardItem` is supported,
 * falling back cleanly to `navigator.clipboard.writeText` or `window.atlas.clipboard.writeText`. */
export async function writeRichClipboard({
  text,
  html,
}: {
  text: string;
  html?: string | undefined;
}): Promise<boolean> {
  if (html !== undefined && html !== "" && (await writeDualMime(text, html))) {
    return true;
  }

  if (typeof navigator !== "undefined" && typeof navigator.clipboard?.writeText === "function") {
    const result = await attempt(Promise.resolve().then(() => navigator.clipboard.writeText(text)));
    if (result.ok) return true;
  }

  const bridgeClipboard = typeof window !== "undefined" ? window.atlas?.clipboard : undefined;
  if (bridgeClipboard && typeof bridgeClipboard.writeText === "function") {
    const result = await attempt(Promise.resolve().then(() => bridgeClipboard.writeText(text)));
    return result.ok && result.value;
  }

  return false;
}
