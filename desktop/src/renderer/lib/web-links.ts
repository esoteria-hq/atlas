// Safe external web links in plain text: http(s)/www links only, never raw HTML or markdown.

type WebLinkSegment =
  { kind: "text"; text: string } | { kind: "link"; label: string; href: string };

const CANDIDATE = /(?:^|[\s([{"'“‘<])((?:https?:\/\/|www\.)[^\s<>"“”]+)/gi;
const EXPLICIT_SCHEME = /^https?:\/\//i;
const TRAILING_PUNCT = /[.,!?;:'"”’]$/;
const SHORT = 42;
const BALANCED_CLOSERS: Record<string, string> = {
  ")": "(",
  "]": "[",
  "}": "{",
};

/** Splits plain text into literal text and safe external web links without dropping or changing
 * any characters. */
export function splitBubbleLinks(text: string): WebLinkSegment[] {
  if (!text) return [];
  const segments: WebLinkSegment[] = [];
  let cursor = 0;

  for (const match of text.matchAll(CANDIDATE)) {
    const raw = match[1];
    if (!raw) continue;
    const matchStart = match.index ?? 0;
    const urlStart = matchStart + match[0].length - raw.length;
    const label = trimTrailing(raw);
    const href = validWebHref(label);
    if (!href) continue;

    if (urlStart > cursor) {
      segments.push({ kind: "text", text: text.slice(cursor, urlStart) });
    }
    segments.push({ kind: "link", label, href });
    cursor = urlStart + label.length;
  }

  if (cursor < text.length) {
    segments.push({ kind: "text", text: text.slice(cursor) });
  }
  return segments;
}

/** A link as it reads: its host and path, no `https://`, `www.` or what follows `?`, cut short. */
export function shortWebUrl(href: string): string {
  let shown: string;
  try {
    const url = new URL(href);
    shown = url.host.replace(/^www\./, "") + url.pathname.replace(/\/$/, "");
  } catch {
    shown = href.replace(/^https?:\/\//, "");
  }
  return shown.length > SHORT ? `${shown.slice(0, SHORT - 1)}…` : shown;
}

function trimTrailing(raw: string): string {
  let end = raw.length;
  while (end > 0) {
    const last = raw[end - 1] ?? "";
    if (TRAILING_PUNCT.test(last)) {
      end -= 1;
      continue;
    }
    const opener = BALANCED_CLOSERS[last];
    if (opener) {
      let opens = 0;
      let closes = 0;
      for (let i = 0; i < end; i += 1) {
        if (raw[i] === opener) opens += 1;
        else if (raw[i] === last) closes += 1;
      }
      if (closes > opens) {
        end -= 1;
        continue;
      }
    }
    break;
  }
  return raw.slice(0, end);
}

function validWebHref(label: string): string | null {
  if (!label) return null;
  const explicit = EXPLICIT_SCHEME.test(label);
  const candidate = explicit ? label : `https://${label}`;
  let url: URL;
  try {
    url = new URL(candidate);
  } catch {
    return null;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return null;
  const host = url.hostname;
  if (!host || host.startsWith(".") || host.endsWith(".") || host.includes("..")) return null;
  if (!explicit) {
    const parts = host.split(".");
    if (parts.length < 3 || parts.some((part) => part.length === 0)) return null;
  }
  return candidate;
}
