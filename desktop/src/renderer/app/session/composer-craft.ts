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

const EMOJI_CATALOG: readonly EmojiEntry[] = [
  { shortcode: "rocket", emoji: "🚀", label: "Rocket" },
  { shortcode: "check", emoji: "✅", label: "Check" },
  { shortcode: "eyes", emoji: "👀", label: "Eyes" },
  { shortcode: "fire", emoji: "🔥", label: "Fire" },
  { shortcode: "thumbsup", emoji: "👍", label: "Thumbs up" },
  { shortcode: "tada", emoji: "🎉", label: "Celebrate" },
  { shortcode: "wave", emoji: "👋", label: "Wave" },
  { shortcode: "heart", emoji: "❤️", label: "Heart" },
  { shortcode: "sparkles", emoji: "✨", label: "Sparkles" },
  { shortcode: "warning", emoji: "⚠️", label: "Warning" },
  { shortcode: "bulb", emoji: "💡", label: "Idea" },
  { shortcode: "calendar", emoji: "📅", label: "Calendar" },
  { shortcode: "memo", emoji: "📝", label: "Memo" },
  { shortcode: "lock", emoji: "🔒", label: "Lock" },
  { shortcode: "bug", emoji: "🐛", label: "Bug" },
  { shortcode: "wrench", emoji: "🔧", label: "Wrench" },
  { shortcode: "clock", emoji: "⏰", label: "Clock" },
  { shortcode: "chart", emoji: "📈", label: "Chart" },
  { shortcode: "star", emoji: "⭐", label: "Star" },
  { shortcode: "clap", emoji: "👏", label: "Clap" },
  { shortcode: "thinking", emoji: "🤔", label: "Thinking" },
  { shortcode: "smile", emoji: "😊", label: "Smile" },
  { shortcode: "ship", emoji: "🚢", label: "Ship" },
  { shortcode: "pray", emoji: "🙏", label: "Thanks" },
  { shortcode: "100", emoji: "💯", label: "Hundred" },
  { shortcode: "pin", emoji: "📌", label: "Pin" },
  { shortcode: "mail", emoji: "✉️", label: "Mail" },
  { shortcode: "phone", emoji: "📞", label: "Phone" },
  { shortcode: "folder", emoji: "📁", label: "Folder" },
  { shortcode: "link", emoji: "🔗", label: "Link" },
  { shortcode: "bell", emoji: "🔔", label: "Bell" },
  { shortcode: "money", emoji: "💰", label: "Money" },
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
