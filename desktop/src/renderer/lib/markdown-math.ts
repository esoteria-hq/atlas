// KaTeX remark/rehype plugin configuration and markdown preprocessing: converts LaTeX \(...\) and
// \[...\] delimiters, expands single-line $$...$$ display blocks, and shields currency dollar
// amounts while leaving fenced code blocks and inline code spans untouched.
import type { Options as ReactMarkdownOptions } from "react-markdown";
import rehypeKatex, { type Options as RehypeKatexOptions } from "rehype-katex";
import remarkMath, { type Options as RemarkMathOptions } from "remark-math";
import { type Fence, fenceAfter } from "./fences";

type MarkdownPluginList = NonNullable<ReactMarkdownOptions["remarkPlugins"]>;
type MarkdownPlugin = MarkdownPluginList[number];

const REMARK_MATH_OPTIONS: RemarkMathOptions = { singleDollarTextMath: true };
// rehype-katex catches KaTeX parse errors internally and retries with throwOnError: false, so its
// Options type omits throwOnError while guaranteeing malformed LaTeX never crashes rendering.
const REHYPE_KATEX_OPTIONS: RehypeKatexOptions = {
  strict: false,
  output: "htmlAndMathml",
};

export const mathRemarkPlugin: MarkdownPlugin = [remarkMath, REMARK_MATH_OPTIONS];
export const mathRehypePlugin: MarkdownPlugin = [rehypeKatex, REHYPE_KATEX_OPTIONS];

export const MATH_REMARK_PLUGINS: MarkdownPluginList = [mathRemarkPlugin];
export const MATH_REHYPE_PLUGINS: MarkdownPluginList = [mathRehypePlugin];

const MATH_FENCE_LINE = /^((?: {0,3}>[ \t]?)*) {0,3}(\${2,})[ \t]*$/;
const QUOTE_PREFIX = /^(?: {0,3}>[ \t]?)+/;
const TRAILING_OPENER = /[([{/"\u201C\u2018,:;]/;
const DASH_IN_PROSE = /[\u2013\u2014]/;
const CURRENCY_WITH_SIGN = /^\d[\d,]*(?:\.\d+)?[kKmMbBtT]?[+-]$/;

/** Prepares markdown for `remark-math` + `rehype-katex`: protects code blocks/spans, converts
 * LaTeX `\(...\)` and `\[...\]`, promotes standalone `$$...$$` to multi-line display blocks, and
 * escapes currency `$` tokens so prices never turn into math. */
export function prepareMathMarkdown(text: string): string {
  if (!text.includes("$") && !text.includes("\\(") && !text.includes("\\[")) return text;

  const lines = text.split("\n");
  const out: string[] = [];
  let proseLines: string[] = [];
  let openFence: Fence | null = null;
  let openMath: { prefix: string; length: number } | null = null;

  const flushProse = () => {
    if (!proseLines.length) return;
    out.push(prepareProse(proseLines.join("\n")));
    proseLines = [];
  };

  for (const line of lines) {
    if (openMath) {
      out.push(line);
      const match = MATH_FENCE_LINE.exec(line);
      if (
        match &&
        (match[1] ?? "") === openMath.prefix &&
        (match[2]?.length ?? 0) >= openMath.length
      ) {
        openMath = null;
      }
      continue;
    }

    const wasFence = openFence;
    let isFence: boolean;
    [openFence, isFence] = fenceAfter(openFence, line);
    if (wasFence || isFence) {
      flushProse();
      out.push(line);
      continue;
    }

    const mathFence = MATH_FENCE_LINE.exec(line);
    if (mathFence) {
      flushProse();
      openMath = { prefix: mathFence[1] ?? "", length: mathFence[2]?.length ?? 2 };
      out.push(line);
      continue;
    }

    proseLines.push(line);
  }

  flushProse();
  return out.join("\n");
}

function prepareProse(src: string): string {
  let out = "";
  let i = 0;

  while (i < src.length) {
    const ch = src[i];

    if (ch === "`") {
      const spanEnd = findCodeSpanEnd(src, i);
      out += src.slice(i, spanEnd);
      i = spanEnd;
      continue;
    }

    if (ch === "\\" && i + 1 < src.length) {
      const step = consumeBackslash(src, i);
      out += step.text;
      i = step.next;
      continue;
    }

    if (ch === "$") {
      const step = consumeDollar(src, i);
      out += step.text;
      i = step.next;
      continue;
    }

    out += ch;
    i += 1;
  }

  return out;
}

function consumeBackslash(src: string, index: number): { text: string; next: number } {
  const next = src[index + 1];
  if (next === "\\" || next === "$" || next === "`") {
    return { text: src.slice(index, index + 2), next: index + 2 };
  }
  if (next === "(") {
    const closeIdx = findEscapedCloser(src, index + 2, ")", true);
    const inner = closeIdx === -1 ? "" : src.slice(index + 2, closeIdx).trim();
    if (inner) return { text: formatInlineMath(inner), next: closeIdx + 2 };
  }
  if (next === "[") {
    const closeIdx = findEscapedCloser(src, index + 2, "]", false);
    const inner = closeIdx === -1 ? "" : src.slice(index + 2, closeIdx).trim();
    if (inner) {
      return { text: formatDisplayMath(src, index, closeIdx + 2, inner, "$$"), next: closeIdx + 2 };
    }
  }
  return { text: "\\", next: index + 1 };
}

function consumeDollar(src: string, index: number): { text: string; next: number } {
  const dollars = runLength(src, index, "$");
  if (dollars >= 2) {
    const closeIdx = findDollarRunCloser(src, index + dollars, dollars);
    const inner = closeIdx === -1 ? "" : src.slice(index + dollars, closeIdx).trim();
    if (inner) {
      return {
        text: formatDisplayMath(src, index, closeIdx + dollars, inner, "$".repeat(dollars)),
        next: closeIdx + dollars,
      };
    }
    return { text: src.slice(index, index + dollars), next: index + dollars };
  }

  const closeIdx = findInlineMathEnd(src, index);
  if (closeIdx !== -1) return { text: src.slice(index, closeIdx + 1), next: closeIdx + 1 };
  return { text: "\\$", next: index + 1 };
}

function runLength(src: string, start: number, char: string): number {
  let end = start;
  while (end < src.length && src[end] === char) end += 1;
  return end - start;
}

function findCodeSpanEnd(src: string, start: number): number {
  const ticks = runLength(src, start, "`");
  let i = start + ticks;
  while (i < src.length) {
    if (src[i] === "`") {
      const len = runLength(src, i, "`");
      if (len === ticks) return i + len;
      i += len;
      continue;
    }
    i += 1;
  }
  return start + ticks;
}

function findEscapedCloser(
  src: string,
  start: number,
  closingChar: string,
  stopAtBlankLine: boolean,
): number {
  let i = start;
  while (i < src.length) {
    const ch = src[i];
    if (ch === "\\" && i + 1 < src.length) {
      if (src[i + 1] === closingChar) return i;
      i += 2;
      continue;
    }
    if (stopAtBlankLine && ch === "\n" && startsBlankLine(src, i + 1)) return -1;
    i += 1;
  }
  return -1;
}

function findDollarRunCloser(src: string, start: number, count: number): number {
  let i = start;
  while (i < src.length) {
    if (src[i] === "\\" && i + 1 < src.length) {
      i += 2;
      continue;
    }
    if (src[i] === "$") {
      const len = runLength(src, i, "$");
      if (len === count) return i;
      i += len;
      continue;
    }
    i += 1;
  }
  return -1;
}

function startsBlankLine(src: string, afterNewline: number): boolean {
  let i = afterNewline;
  while (i < src.length && (src[i] === " " || src[i] === "\t")) i += 1;
  return i < src.length && src[i] === "\n";
}

function formatInlineMath(inner: string): string {
  if (!inner.includes("$")) return `$${inner}$`;
  // micromark-extension-math closes single-dollar math on any `$` inside, so inline math
  // containing a literal `$` uses a double-dollar inline delimiter instead.
  const padded = inner.startsWith("$") || inner.endsWith("$") ? ` ${inner} ` : inner;
  return `$$${padded}$$`;
}

function formatDisplayMath(
  src: string,
  start: number,
  end: number,
  inner: string,
  fence: string,
): string {
  const lineStart = src.lastIndexOf("\n", start - 1) + 1;
  const lineEndIndex = src.indexOf("\n", end);
  const lineEnd = lineEndIndex === -1 ? src.length : lineEndIndex;
  const beforeOnLine = src.slice(lineStart, start);
  const afterOnLine = src.slice(end, lineEnd);

  if (hasUnescapedPipe(beforeOnLine) || hasUnescapedPipe(afterOnLine)) {
    return `${fence}${inner}${fence}`;
  }

  const quoteMatch = QUOTE_PREFIX.exec(beforeOnLine);
  const quotePrefix = quoteMatch ? quoteMatch[0] : "";
  const leadingContent = beforeOnLine.slice(quotePrefix.length).trim();
  const trailingContent = afterOnLine.trim();

  const body = quotePrefix
    ? inner
        .split("\n")
        .map((line) => (line.startsWith(quotePrefix) ? line : `${quotePrefix}${line}`))
        .join("\n")
    : inner;

  const before = leadingContent ? `\n${quotePrefix}` : "";
  const after = trailingContent ? `\n${quotePrefix}` : "";
  return `${before}${fence}\n${body}\n${quotePrefix}${fence}${after}`;
}

function hasUnescapedPipe(segment: string): boolean {
  for (let i = 0; i < segment.length; i += 1) {
    if (segment[i] === "\\") {
      i += 1;
      continue;
    }
    if (segment[i] === "|") return true;
  }
  return false;
}

function findInlineMathEnd(src: string, openIdx: number): number {
  const prev = openIdx > 0 ? src[openIdx - 1] : undefined;
  if (prev !== undefined && isDigit(prev)) return -1;

  const first = src[openIdx + 1];
  if (first === undefined || isWhitespace(first)) return -1;

  let j = openIdx + 1;
  while (j < src.length) {
    const ch = src[j];
    if (ch === "\\" && j + 1 < src.length && src[j + 1] !== "$") {
      // Inside single-dollar math, remark-math does not treat `\$` as escaped; stop on `$` below.
      j += 2;
      continue;
    }
    if (ch === "\n" && startsBlankLine(src, j + 1)) return -1;
    if (ch === "`") return -1;
    if (ch === "$") {
      if (src[j + 1] === "$" || j === openIdx + 1) return -1;

      const beforeClose = src[j - 1];
      if (beforeClose === undefined || isWhitespace(beforeClose)) return -1;

      const afterClose = src[j + 1];
      if (afterClose !== undefined && isDigit(afterClose)) return -1;

      const content = src.slice(openIdx + 1, j);
      return isPlausibleInlineMath(content) ? j : -1;
    }
    j += 1;
  }
  return -1;
}

function isPlausibleInlineMath(content: string): boolean {
  if (content.includes("**") || content.includes("__") || content.includes("~~")) return false;
  if (DASH_IN_PROSE.test(content)) return false;
  if (CURRENCY_WITH_SIGN.test(content)) return false;

  const lastIdx = content.length - 1;
  const last = content[lastIdx];
  if (last === undefined) return false;
  if (!isEscaped(content, lastIdx)) {
    if (TRAILING_OPENER.test(last)) return false;
    if (last === "*" || last === "_") {
      const before = lastIdx > 0 ? content[lastIdx - 1] : undefined;
      if (before === undefined || /[\s,;:(["\u201C\u2018-]/.test(before)) return false;
    }
  }
  return true;
}

function isEscaped(src: string, index: number): boolean {
  let slashes = 0;
  let i = index - 1;
  while (i >= 0 && src[i] === "\\") {
    slashes += 1;
    i -= 1;
  }
  return slashes % 2 === 1;
}

function isDigit(ch: string): boolean {
  return ch >= "0" && ch <= "9";
}

function isWhitespace(ch: string): boolean {
  return ch === " " || ch === "\t" || ch === "\n" || ch === "\r";
}
