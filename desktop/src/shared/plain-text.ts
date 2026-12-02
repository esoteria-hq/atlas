// An answer as Tab types it and Copy copies it: the capsule shows Compose's answers as markdown,
// but an email or a document gets the words, not the marks.

const LINK = /\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g;
// Emphasis only where it wraps words: `2 * 3` and snake_case_names are left alone.
const STRONG = /(\*\*|__)(?=\S)([^\n]*?\S)\1/g;
const EMPHASIS = /(?<![\w*])([*_])(?=\S)([^\n*_]*?\S)\1(?![\w*])/g;
const CODE = /`([^`\n]+)`/g;
const HEADING = /^#{1,6}\s+/gm;
const STAR_BULLET = /^(\s*)[*+]\s+/gm;

/** `markdown` with its marks taken out: links as their words and address, `*` bullets as `-`. */
export function plainText(markdown: string): string {
  return markdown
    .replace(LINK, (_whole, words: string, url: string) =>
      words === url ? url : `${words} (${url})`,
    )
    .replace(STRONG, "$2")
    .replace(EMPHASIS, "$2")
    .replace(CODE, "$1")
    .replace(HEADING, "")
    .replace(STAR_BULLET, "$1- ");
}
