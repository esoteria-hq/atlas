// The main window's content security policy: what the renderer may load, and from where.
import { globSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const html = readFileSync(new URL("../src/renderer/index.html", import.meta.url), "utf8");
const policy = /http-equiv="Content-Security-Policy"\s+content="([^"]+)"/.exec(html)?.[1] ?? "";
const sources = (directive: string) =>
  policy
    .split(";")
    .map((part) => part.trim().split(/\s+/))
    .find(([name]) => name === directive)
    ?.slice(1) ?? [];

describe("the main window's content security policy", () => {
  it("lets pictures and videos Atlas made show from their local copies", () => {
    expect(sources("img-src")).toContain("blob:");
    expect(sources("media-src")).toContain("blob:");
  });

  it("still reaches nothing outside but Atlas's sockets", () => {
    expect(sources("connect-src")).toEqual(["'self'", "ws:", "wss:"]);
    expect(sources("script-src")).toEqual(["'self'"]);
  });
});

describe("frames in the main window", () => {
  it("may load only sealed pages", () => {
    expect(sources("frame-src")).toEqual(["atlas-page:"]);
  });
});

// ink-4 is for marks only (main-window.css): about 3:1 on paper, too faint for words. Text takes
// ink-3 at the least. A mark is an icon or a lone separator glyph; anything else wearing
// text-ink-4 or placeholder:text-ink-4 is words.
const RENDERER = join(__dirname, "..", "src", "renderer");
const TSX = globSync("**/*.tsx", { cwd: RENDERER });
const SEPARATORS = new Set(["/", "\u00b7", "|"]);

function inkFourOnWords(code: string): string[] {
  const offenders: string[] = [];
  for (const match of code.matchAll(/(^|[\s"'`])(placeholder:)?text-ink-4(?![\w-])/g)) {
    const at = match.index ?? 0;
    const line = code.slice(0, at).split("\n").length;
    if (match[2]) {
      offenders.push(`line ${line}: placeholder:text-ink-4`);
      continue;
    }
    const tag = /<([A-Za-z.]+)[^<]*$/.exec(code.slice(0, at))?.[1];
    if (tag === "Icon") continue;
    const close = code.indexOf(">", at);
    const content = code.slice(close + 1, code.indexOf("<", close)).trim();
    if (SEPARATORS.has(content)) continue;
    offenders.push(`line ${line}: text-ink-4 on <${tag ?? "?"}>`);
  }
  return offenders;
}

describe("faint ink in the renderer", () => {
  it.each(TSX)("%s keeps ink-4 off words", (file) => {
    const code = readFileSync(join(RENDERER, file), "utf8");
    expect(inkFourOnWords(code), "words take text-ink-3; ink-4 is for marks").toEqual([]);
  });

  it("catches ink-4 on words and lets marks keep it", () => {
    expect(inkFourOnWords('<span className="text-faint text-ink-4">9 AM</span>')).toHaveLength(1);
    expect(inkFourOnWords('<input className="placeholder:text-ink-4" />')).toHaveLength(1);
    expect(inkFourOnWords('<span className="text-ink-4">/</span>')).toEqual([]);
    expect(inkFourOnWords('<Icon name="chat" className="text-ink-4" />')).toEqual([]);
    expect(inkFourOnWords('<summary className="marker:text-ink-4">Costs</summary>')).toEqual([]);
  });
});

// Plus Jakarta Sans ships at 400, 500 and 700 only: a 600 is a weight that isn't there, drawn as the 700 face
// in the main window and smeared by the browser in the capsule. Bold is 700.
const STYLED = globSync("**/*.{ts,tsx,css}", { cwd: RENDERER });

describe("font weights in the renderer", () => {
  it.each(STYLED)("%s asks only for a weight that ships", (file) => {
    const lines = readFileSync(join(RENDERER, file), "utf8")
      .split("\n")
      .filter((line) =>
        /font-semibold|font-weight:\s*600|\b600 [\d.]+px|fontWeight:[^,}]*600/.test(line),
      );
    expect(lines, "use font-bold / 700").toEqual([]);
  });
});
