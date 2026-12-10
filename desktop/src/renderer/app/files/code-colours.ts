// Colours for a code preview: Shiki with GitHub's light theme and its JavaScript regex engine.
import { createHighlighterCore, type HighlighterCore } from "shiki/core";
// Shiki's JavaScript regex engine, so no WebAssembly loads.
import { createJavaScriptRegexEngine } from "shiki/engine/javascript";

export interface Coloured {
  text: string;
  color?: string;
  italic: boolean;
  bold: boolean;
}

// Shiki's FontStyle flags.
const ITALIC = 1;
const BOLD = 2;

let highlighter: Promise<HighlighterCore> | null = null;

function loaded(): Promise<HighlighterCore> {
  highlighter ??= createHighlighterCore({
    themes: [import("shiki/themes/github-light-default.mjs")],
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
    ],
    engine: createJavaScriptRegexEngine(),
  });
  return highlighter;
}

export async function colourLines(text: string, language: string): Promise<Coloured[][]> {
  const shiki = await loaded();
  const { tokens } = shiki.codeToTokens(text, { lang: language, theme: "github-light-default" });
  return tokens.map((line) =>
    line.map((token) => ({
      text: token.content,
      ...(token.color !== undefined ? { color: token.color } : {}),
      italic: ((token.fontStyle ?? 0) & ITALIC) !== 0,
      bold: ((token.fontStyle ?? 0) & BOLD) !== 0,
    })),
  );
}
