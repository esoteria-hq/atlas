// Copy rules over what the app ships. Old Atlas's (its tests/copy_law.test.ts) over the renderer:
// no em dashes, no spaced hyphen standing in for one, one ellipsis character, and no emoji. And over
// the renderer and main alike: never "the rep". Comments aren't copy and are left out. Every file is
// found by glob, so a new screen is covered the moment it exists.
import { globSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const RENDERER = join(__dirname, "..", "src", "renderer");
const FILES = globSync("**/*.{ts,tsx}", { cwd: RENDERER });

function withoutComments(code: string): string {
  return code
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/^\s*\/\/.*$/gm, "")
    .replace(/\/\/.*$/gm, "");
}

/** A string that is only the empty-value glyph ("—", "— / —") is typography, not a sentence. */
function withoutEmptyGlyphs(code: string): string {
  return code.replace(/(["'`])[\s/]*—[—\s/]*\1/g, "");
}

/** String contents only, with template expressions blanked: they're code, not copy. */
function stringLiterals(code: string): string[] {
  return [...code.matchAll(/"([^"\n]*)"|'([^'\n]*)'|`([^`\n]*)`/g)].map((match) =>
    (match[1] ?? match[2] ?? match[3] ?? "").replace(/\$\{[^}]*\}/g, "\u0001"),
  );
}

const SPACED_HYPHEN = /[A-Za-z]{2,}\s-\s[A-Za-z]{2,}/;
const CODE_ISH_ELLIPSIS = /[[\]{}<>|/\\-]\s*\.\.\.|\.\.\.\s*[[\]{}<>|/\\]/;
const EMOJI = /\p{Extended_Pictographic}/u;

const source = (file: string) => withoutComments(readFileSync(join(RENDERER, file), "utf8"));

describe("the renderer's copy", () => {
  it.each(FILES)("%s has no em dash", (file) => {
    const lines = withoutEmptyGlyphs(source(file))
      .split("\n")
      .filter((line) => line.includes("—"));
    expect(lines, "use a period, a colon or a comma").toEqual([]);
  });

  it.each(FILES)("%s has no spaced hyphen standing in for a dash", (file) => {
    const offenders = stringLiterals(source(file)).filter((text) => SPACED_HYPHEN.test(text));
    expect(offenders, "a hyphen joins, it doesn't separate").toEqual([]);
  });

  it.each(FILES)("%s uses the ellipsis character", (file) => {
    const offenders = stringLiterals(source(file)).filter(
      (text) => text.includes("...") && !CODE_ISH_ELLIPSIS.test(text),
    );
    expect(offenders, 'use "…", not three full stops').toEqual([]);
  });

  it.each(FILES)("%s has no emoji", (file) => {
    const lines = source(file)
      .split("\n")
      .filter((line) => EMOJI.test(line));
    expect(lines, "icons lead and words follow; never an emoji").toEqual([]);
  });
});

describe("the rules can't become loopholes", () => {
  it("exempts only a string that is nothing but the empty glyph", () => {
    expect(withoutEmptyGlyphs('{value || "—"}')).not.toContain("—");
    expect(withoutEmptyGlyphs('sub={" — nothing sends without you."}')).toContain("—");
  });

  it("catches a spaced hyphen in prose but leaves arithmetic and hyphenated words alone", () => {
    const flagged = (code: string) => stringLiterals(code).some((t) => SPACED_HYPHEN.test(t));
    expect(flagged('x = "Nothing is dropped - it\'s queued."')).toBe(true);
    expect(flagged("const last = parts.length - 1;")).toBe(false);
    expect(flagged('t = "a shared-secret header";')).toBe(false);
  });
});

// What the app says, in the renderer and in main's answers (a refusal reaches the user on Home and
// Atlas's model alike), never calls the user "the rep": GLOSSARY.md names them the user, and copy
// speaks to them or plainly says what to do.
const MAIN = join(__dirname, "..", "src", "main");
const SPOKEN = [
  ...FILES.map((file) => join("src", "renderer", file)),
  ...globSync("**/*.ts", { cwd: MAIN }).map((file) => join("src", "main", file)),
];

describe("what the app says", () => {
  it.each(SPOKEN)("%s never calls the user the rep", (path) => {
    const code = readFileSync(join(__dirname, "..", path), "utf8");
    const offenders = stringLiterals(withoutComments(code)).filter((text) =>
      /\bthe rep\b|\brep's\b/i.test(text),
    );
    expect(offenders, 'say "you", or say plainly what to do').toEqual([]);
  });
});
