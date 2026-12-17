// Pure composer typing ergonomics: -> to → ligature, :emoji: autocomplete, and Markdown list/quote
// continuation on newline.

export interface EmojiEntry {
  shortcode: string;
  emoji: string;
  label: string;
}

interface EmojiMatch {
  start: number;
  end: number;
  query: string;
  items: readonly EmojiEntry[];
}

interface TextEdit {
  text: string;
  caret: number;
}

const glyph = (...codes: number[]): string => String.fromCodePoint(...codes);

const EMOJI_CATALOG: readonly EmojiEntry[] = [
  { shortcode: "rocket", emoji: glyph(0x1f680), label: "Rocket" },
  { shortcode: "check", emoji: glyph(0x2705), label: "Check" },
  { shortcode: "eyes", emoji: glyph(0x1f440), label: "Eyes" },
  { shortcode: "fire", emoji: glyph(0x1f525), label: "Fire" },
  { shortcode: "thumbsup", emoji: glyph(0x1f44d), label: "Thumbs up" },
  { shortcode: "tada", emoji: glyph(0x1f389), label: "Celebrate" },
  { shortcode: "wave", emoji: glyph(0x1f44b), label: "Wave" },
  { shortcode: "heart", emoji: glyph(0x2764, 0xfe0f), label: "Heart" },
  { shortcode: "sparkles", emoji: glyph(0x2728), label: "Sparkles" },
  { shortcode: "warning", emoji: glyph(0x26a0, 0xfe0f), label: "Warning" },
  { shortcode: "bulb", emoji: glyph(0x1f4a1), label: "Idea" },
  { shortcode: "calendar", emoji: glyph(0x1f4c5), label: "Calendar" },
  { shortcode: "memo", emoji: glyph(0x1f4dd), label: "Memo" },
  { shortcode: "lock", emoji: glyph(0x1f512), label: "Lock" },
  { shortcode: "bug", emoji: glyph(0x1f41b), label: "Bug" },
  { shortcode: "wrench", emoji: glyph(0x1f527), label: "Wrench" },
  { shortcode: "clock", emoji: glyph(0x23f0), label: "Clock" },
  { shortcode: "chart", emoji: glyph(0x1f4c8), label: "Chart" },
  { shortcode: "star", emoji: glyph(0x2b50), label: "Star" },
  { shortcode: "clap", emoji: glyph(0x1f44f), label: "Clap" },
  { shortcode: "thinking", emoji: glyph(0x1f914), label: "Thinking" },
  { shortcode: "smile", emoji: glyph(0x1f60a), label: "Smile" },
  { shortcode: "ship", emoji: glyph(0x1f6a2), label: "Ship" },
  { shortcode: "pray", emoji: glyph(0x1f64f), label: "Thanks" },
  { shortcode: "100", emoji: glyph(0x1f4af), label: "Hundred" },
  { shortcode: "pin", emoji: glyph(0x1f4cc), label: "Pin" },
  { shortcode: "mail", emoji: glyph(0x2709, 0xfe0f), label: "Mail" },
  { shortcode: "phone", emoji: glyph(0x1f4de), label: "Phone" },
  { shortcode: "folder", emoji: glyph(0x1f4c1), label: "Folder" },
  { shortcode: "link", emoji: glyph(0x1f517), label: "Link" },
  { shortcode: "bell", emoji: glyph(0x1f514), label: "Bell" },
  { shortcode: "money", emoji: glyph(0x1f4b0), label: "Money" },
];

const MAX_EMOJI_RESULTS = 6;
const EMOJI_QUERY = /(?:^|[\s(]):([a-z0-9_+-]{1,20})$/i;

function insideInlineCode(text: string, caret: number): boolean {
  let backticks = 0;
  for (let i = 0; i < caret && i < text.length; i += 1) {
    if (text[i] === "`") backticks += 1;
  }
  return backticks % 2 === 1;
}

/** Converts a freshly typed `-> ` sequence outside inline code spans into `→ `. */
export function applySmartTypography(text: string, caret: number): TextEdit | null {
  if (caret < 3 || insideInlineCode(text, caret)) return null;
  if (text.slice(caret - 3, caret) !== "-> ") return null;
  const before = caret >= 4 ? text[caret - 4] : undefined;
  if (before === "-" || before === "<") return null;
  const nextText = `${text.slice(0, caret - 3)}→ ${text.slice(caret)}`;
  return { text: nextText, caret: caret - 1 };
}

/** Finds an active `:shortcode` query directly before the caret, outside inline code spans. */
export function activeEmojiQuery(text: string, caret: number): EmojiMatch | null {
  if (caret <= 1 || insideInlineCode(text, caret)) return null;
  const before = text.slice(0, caret);
  const match = EMOJI_QUERY.exec(before);
  if (!match?.[1]) return null;
  const query = match[1].toLowerCase();
  const start = caret - query.length - 1;
  const items = EMOJI_CATALOG.filter(
    (entry) =>
      entry.shortcode.startsWith(query) ||
      entry.shortcode.includes(query) ||
      entry.label.toLowerCase().includes(query),
  )
    .sort((a, b) => Number(b.shortcode.startsWith(query)) - Number(a.shortcode.startsWith(query)))
    .slice(0, MAX_EMOJI_RESULTS);
  if (items.length === 0) return null;
  return { start, end: caret, query, items };
}

/** Replaces the active `:shortcode` query with the selected emoji and a trailing space. */
export function applyEmojiChoice(text: string, match: EmojiMatch, emoji: string): TextEdit {
  const after = text.slice(match.end);
  const spacer = after.startsWith(" ") ? "" : " ";
  const nextText = `${text.slice(0, match.start)}${emoji}${spacer}${after}`;
  return { text: nextText, caret: match.start + emoji.length + spacer.length };
}

const BULLET_LINE = /^(\s*)([-*])\s+(.*)$/;
const ORDERED_LINE = /^(\s*)(\d+)\.\s+(.*)$/;
const QUOTE_LINE = /^(\s*)(>)\s+(.*)$/;

/** Continues Markdown bullets (`- `, `* `), numbered lists (`1. `), and blockquotes (`> `) on
 * newline, or exits an empty list/quote line cleanly. Returns null for plain paragraphs. */
export function continueMarkdownLine(text: string, caret: number): TextEdit | null {
  const lineStart = text.lastIndexOf("\n", Math.max(0, caret - 1)) + 1;
  const beforeCaret = text.slice(lineStart, caret);
  const afterCaret = text.slice(caret);

  const bullet = BULLET_LINE.exec(beforeCaret);
  if (bullet) {
    const [, indent = "", marker = "-", body = ""] = bullet;
    if (!body.trim() && (!afterCaret || afterCaret.startsWith("\n"))) {
      return { text: `${text.slice(0, lineStart)}${afterCaret}`, caret: lineStart };
    }
    const insert = `\n${indent}${marker} `;
    return { text: `${text.slice(0, caret)}${insert}${afterCaret}`, caret: caret + insert.length };
  }

  const ordered = ORDERED_LINE.exec(beforeCaret);
  if (ordered) {
    const [, indent = "", num = "1", body = ""] = ordered;
    if (!body.trim() && (!afterCaret || afterCaret.startsWith("\n"))) {
      return { text: `${text.slice(0, lineStart)}${afterCaret}`, caret: lineStart };
    }
    const nextNum = Number(num) + 1;
    const insert = `\n${indent}${nextNum}. `;
    return { text: `${text.slice(0, caret)}${insert}${afterCaret}`, caret: caret + insert.length };
  }

  const quote = QUOTE_LINE.exec(beforeCaret);
  if (quote) {
    const [, indent = "", marker = ">", body = ""] = quote;
    if (!body.trim() && (!afterCaret || afterCaret.startsWith("\n"))) {
      return { text: `${text.slice(0, lineStart)}${afterCaret}`, caret: lineStart };
    }
    const insert = `\n${indent}${marker} `;
    return { text: `${text.slice(0, caret)}${insert}${afterCaret}`, caret: caret + insert.length };
  }

  return null;
}
