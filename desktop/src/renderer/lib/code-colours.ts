// Shared Shiki syntax highlighter using the zero-WASM JS regex engine and GitHub light/dark themes.
import type { HighlighterCore } from "shiki/core";

export interface Coloured {
  text: string;
  color?: string;
  italic: boolean;
  bold: boolean;
}

export type CodeTheme = "light" | "dark";

interface NormalizedLanguage {
  shikiLang: string | null;
  displayLabel: string | null;
}

// Shiki's FontStyle flags.
const ITALIC = 1;
const BOLD = 2;

const MAX_CACHE_ENTRIES = 256;
const MAX_CACHED_TEXT_LENGTH = 50_000;

const THEME_NAMES: Record<CodeTheme, string> = {
  light: "github-light-default",
  dark: "github-dark-default",
};

const LANGUAGE_ALIASES: Record<string, { shikiLang: string; displayLabel: string }> = {
  py: { shikiLang: "python", displayLabel: "python" },
  python: { shikiLang: "python", displayLabel: "python" },
  js: { shikiLang: "javascript", displayLabel: "javascript" },
  mjs: { shikiLang: "javascript", displayLabel: "javascript" },
  cjs: { shikiLang: "javascript", displayLabel: "javascript" },
  javascript: { shikiLang: "javascript", displayLabel: "javascript" },
  jsx: { shikiLang: "javascript", displayLabel: "jsx" },
  ts: { shikiLang: "typescript", displayLabel: "typescript" },
  mts: { shikiLang: "typescript", displayLabel: "typescript" },
  cts: { shikiLang: "typescript", displayLabel: "typescript" },
  typescript: { shikiLang: "typescript", displayLabel: "typescript" },
  tsx: { shikiLang: "tsx", displayLabel: "tsx" },
  json: { shikiLang: "json", displayLabel: "json" },
  jsonc: { shikiLang: "json", displayLabel: "json" },
  yml: { shikiLang: "yaml", displayLabel: "yaml" },
  yaml: { shikiLang: "yaml", displayLabel: "yaml" },
  html: { shikiLang: "html", displayLabel: "html" },
  htm: { shikiLang: "html", displayLabel: "html" },
  css: { shikiLang: "css", displayLabel: "css" },
  sql: { shikiLang: "sql", displayLabel: "sql" },
  sh: { shikiLang: "shellscript", displayLabel: "sh" },
  bash: { shikiLang: "shellscript", displayLabel: "bash" },
  zsh: { shikiLang: "shellscript", displayLabel: "zsh" },
  shell: { shikiLang: "shellscript", displayLabel: "shell" },
  shellscript: { shikiLang: "shellscript", displayLabel: "shell" },
  md: { shikiLang: "markdown", displayLabel: "markdown" },
  markdown: { shikiLang: "markdown", displayLabel: "markdown" },
  rs: { shikiLang: "rust", displayLabel: "rust" },
  rust: { shikiLang: "rust", displayLabel: "rust" },
  go: { shikiLang: "go", displayLabel: "go" },
  golang: { shikiLang: "go", displayLabel: "go" },
  diff: { shikiLang: "diff", displayLabel: "diff" },
  patch: { shikiLang: "diff", displayLabel: "diff" },
};

let highlighter: Promise<HighlighterCore> | null = null;
const cache = new Map<string, Coloured[][]>();

async function createHighlighter(): Promise<HighlighterCore> {
  const [{ createHighlighterCore }, { createJavaScriptRegexEngine }] = await Promise.all([
    import("shiki/core"),
    import("shiki/engine/javascript"),
  ]);
  return createHighlighterCore({
    themes: [
      import("shiki/themes/github-light-default.mjs"),
      import("shiki/themes/github-dark-default.mjs"),
    ],
    langs: [
      import("shiki/langs/python.mjs"),
      import("shiki/langs/javascript.mjs"),
      import("shiki/langs/typescript.mjs"),
      import("shiki/langs/tsx.mjs"),
      import("shiki/langs/json.mjs"),
      import("shiki/langs/yaml.mjs"),
      import("shiki/langs/html.mjs"),
      import("shiki/langs/css.mjs"),
      import("shiki/langs/sql.mjs"),
      import("shiki/langs/shellscript.mjs"),
      import("shiki/langs/markdown.mjs"),
      import("shiki/langs/rust.mjs"),
      import("shiki/langs/go.mjs"),
      import("shiki/langs/diff.mjs"),
    ],
    engine: createJavaScriptRegexEngine(),
  });
}

function loaded(): Promise<HighlighterCore> {
  if (!highlighter) {
    highlighter = createHighlighter();
  }
  return highlighter;
}

function plainLines(text: string): Coloured[][] {
  return text.split("\n").map((line) => (line ? [{ text: line, italic: false, bold: false }] : []));
}

function readCache(key: string): Coloured[][] | undefined {
  const cached = cache.get(key);
  if (!cached) return undefined;
  cache.delete(key);
  cache.set(key, cached);
  return cached;
}

function writeCache(key: string, lines: Coloured[][]): void {
  if (cache.has(key)) {
    cache.delete(key);
  } else if (cache.size >= MAX_CACHE_ENTRIES) {
    const oldest = cache.keys().next().value;
    if (oldest !== undefined) cache.delete(oldest);
  }
  cache.set(key, lines);
}

/** Normalizes a fenced code language token or `language-xxx` class into a Shiki grammar and
 * display label. */
export function normalizeCodeLanguage(raw?: string): NormalizedLanguage {
  if (!raw) return { shikiLang: null, displayLabel: null };
  const first = raw.trim().split(/\s+/)[0]?.toLowerCase() ?? "";
  const cleaned = first.startsWith("language-") ? first.slice("language-".length) : first;
  if (!cleaned) return { shikiLang: null, displayLabel: null };
  const match = Object.hasOwn(LANGUAGE_ALIASES, cleaned) ? LANGUAGE_ALIASES[cleaned] : undefined;
  if (match) return { shikiLang: match.shikiLang, displayLabel: match.displayLabel };
  return { shikiLang: null, displayLabel: cleaned };
}

/** Reads already-highlighted lines from the in-memory LRU cache without triggering Shiki. */
export function peekColourLines(
  text: string,
  language: string,
  theme: CodeTheme = "light",
): Coloured[][] | undefined {
  const { shikiLang } = normalizeCodeLanguage(language);
  if (!shikiLang) return undefined;
  return cache.get(`${theme}:${shikiLang}:${text}`);
}

export async function colourLines(
  text: string,
  language: string,
  theme: CodeTheme = "light",
  options: { cache?: boolean } = {},
): Promise<Coloured[][]> {
  const { shikiLang } = normalizeCodeLanguage(language);
  if (!shikiLang) return plainLines(text);

  const cacheKey = `${theme}:${shikiLang}:${text}`;
  const cached = readCache(cacheKey);
  if (cached) return cached;

  const shiki = await loaded();
  const { tokens } = shiki.codeToTokens(text, {
    lang: shikiLang,
    theme: THEME_NAMES[theme],
  });
  const lines = tokens.map((line) =>
    line.map((token) => ({
      text: token.content,
      ...(token.color !== undefined ? { color: token.color } : {}),
      italic: ((token.fontStyle ?? 0) & ITALIC) !== 0,
      bold: ((token.fontStyle ?? 0) & BOLD) !== 0,
    })),
  );
  if (options.cache !== false && text.length <= MAX_CACHED_TEXT_LENGTH) writeCache(cacheKey, lines);
  return lines;
}
