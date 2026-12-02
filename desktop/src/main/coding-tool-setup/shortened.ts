// What of a Coding tool setup's words may leave this Mac: one line, at most 160 characters, with
// every secret, link, email and file path put out of it first. The patterns are Grok Bot's own
// (`~/code/grok-re/static/v0793/extracted/dist/local-exec-daemon/main.cjs`, its `bp`).

/** The longest title or excerpt the engine takes (`coding_tool_setup.LONGEST_TEXT`). */
export const LONGEST = 160;

// Keys and tokens by their known shapes, then any long run of key-like characters after = or :,
// and any long hex string.
const SECRETS = [
  /\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}\b/g,
  /\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{16,}\b/g,
  /\bxox[abpors]-[A-Za-z0-9-]{10,}\b/g,
  /\bAKIA[0-9A-Z]{16}\b/g,
  /\bAIza[0-9A-Za-z_-]{30,}\b/g,
  /\bBearer\s+[A-Za-z0-9._~+/=-]{16,}/gi,
  /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b/g,
  /(?<=[=:]\s?)[A-Za-z0-9+/_-]{32,}={0,2}(?![A-Za-z0-9+/_-])/g,
  /\b[A-Fa-f0-9]{32,}\b/g,
];
const LINK = /\b[a-z][a-z0-9+.-]*:\/\/[^\s<>"'`]+/gi;
const EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
const UNIX_PATH = /(?<![\w.:-])(?:~|\.{1,2})?(?:\/[^\s/<>"'`,;)]+){2,}\/?/g;
const WINDOWS_PATH = /\b[A-Za-z]:\\(?:[^\s\\<>"'`,;)]+\\?)+/g;

/** `text` on one line with its secrets, links, emails and paths replaced by [redacted], [link],
 * [email] and [path], cut to `longest` characters with an ellipsis. */
export function shortened(text: string, longest = LONGEST): string {
  let said = text.replace(/\s+/g, " ").trim();
  for (const secret of SECRETS) said = said.replace(secret, "[redacted]");
  said = said
    .replace(LINK, "[link]")
    .replace(EMAIL, "[email]")
    .replace(WINDOWS_PATH, "[path]")
    .replace(UNIX_PATH, "[path]");
  return cut(said, longest);
}

/** A command's name from its folders ("team", "standup.md" reads "team:standup"), each part
 * shortened alone, then the whole cut to `LONGEST`. */
export function namespaced(parts: readonly string[]): string {
  return cut(parts.map((part) => shortened(part, Number.POSITIVE_INFINITY)).join(":"), LONGEST);
}

function cut(text: string, longest: number): string {
  return text.length > longest ? `${text.slice(0, longest - 1).trimEnd()}…` : text;
}
