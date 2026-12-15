// Pure formatter and parser for Quote-Reply messages (> quote lines, blank line, body).

export interface QuotedReply {
  messageId: string;
  role: "atlas" | "rep";
  text: string;
}

const MAX_QUOTE_CHARS = 600;
const ELLIPSIS = "…";
const QUOTE_LINE = /^>(?: (.*)|$)/;

function safeSlice(text: string, limit: number): string {
  if (limit <= 0) return "";
  const end =
    limit < text.length &&
    text.charCodeAt(limit - 1) >= 0xd800 &&
    text.charCodeAt(limit - 1) <= 0xdbff
      ? limit - 1
      : limit;
  return text.slice(0, end);
}

/** Trims whitespace, normalizes newlines, collapses 3+ newlines, and caps at 600 chars. */
export function normalizeQuotedText(raw: string): string {
  const cleaned = raw
    .replace(/\r\n?/g, "\n")
    .trim()
    .replace(/\n{3,}/g, "\n\n");
  if (!cleaned) return "";
  if (cleaned.length <= MAX_QUOTE_CHARS) return cleaned;

  const limit = MAX_QUOTE_CHARS - ELLIPSIS.length;
  const candidate = safeSlice(cleaned, limit);
  const boundary = candidate.search(/\s\S*$/);
  const clipped =
    boundary >= Math.floor(limit * 0.5)
      ? candidate.slice(0, boundary).trimEnd()
      : candidate.trimEnd();
  return `${clipped}${ELLIPSIS}`;
}

/** Formats a quoted message and non-empty reply body as a Markdown blockquote followed by body. */
export function formatQuotedSend(quote: QuotedReply, body: string): string {
  const trimmedBody = body.trim();
  if (!trimmedBody) return "";
  const normalizedQuote = normalizeQuotedText(quote.text);
  if (!normalizedQuote) return trimmedBody;
  const quotedLines = normalizedQuote.split("\n").map((line) => (line === "" ? ">" : `> ${line}`));
  return `${quotedLines.join("\n")}\n\n${trimmedBody}`;
}

/** Splits a leading blockquote + blank line + body, leaving standalone blockquotes whole. */
export function splitLeadingQuote(text: string): { quote: string | null; body: string } {
  if (!text) return { quote: null, body: text };
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const quoteLines: string[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    if (line === undefined) break;
    const match = QUOTE_LINE.exec(line);
    if (!match) break;
    quoteLines.push(match[1] ?? "");
    index += 1;
  }

  if (quoteLines.length === 0) return { quote: null, body: text };
  const separator = lines[index];
  if (separator === undefined || separator.trim() !== "") return { quote: null, body: text };

  let bodyStart = index + 1;
  while (bodyStart < lines.length && lines[bodyStart]?.trim() === "") bodyStart += 1;
  if (bodyStart >= lines.length) return { quote: null, body: text };

  const quote = quoteLines.join("\n");
  if (!quote.trim()) return { quote: null, body: text };

  const body = lines.slice(bodyStart).join("\n");
  if (!body.trim()) return { quote: null, body: text };

  return { quote, body };
}
