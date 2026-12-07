// The keyboard's outline is drawn whole on an element skipped out of view.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

const APP = join(__dirname, "../../src/renderer/app");
const SKIPPED = "[content-visibility:auto]";

function classAttribute(source: string, at: number): string {
  const start = source.lastIndexOf("className=", at);
  const open = start + "className=".length;
  const quote = source.charAt(open);
  if (quote !== "{") return source.slice(start, source.indexOf(quote, open + 1) + 1);
  let depth = 0;
  for (let i = open; i < source.length; i += 1) {
    if (source[i] === "{") depth += 1;
    if (source[i] === "}" && --depth === 0) return source.slice(start, i + 1);
  }
  return source.slice(start);
}

it("holds every skipped element under app/ to a clip margin or a step-out", () => {
  const found: string[] = [];
  const bare: string[] = [];
  for (const file of readdirSync(APP, { recursive: true, encoding: "utf8" })) {
    if (!/\.tsx?$/.test(file)) continue;
    const source = readFileSync(join(APP, file), "utf8");
    for (let at = source.indexOf(SKIPPED); at >= 0; at = source.indexOf(SKIPPED, at + 1)) {
      found.push(file);
      const classes = classAttribute(source, at);
      const kept =
        classes.includes("[overflow-clip-margin:") ||
        classes.includes("[content-visibility:visible]");
      if (!kept) bare.push(file);
    }
  }
  console.log(`${found.length} ${SKIPPED} strings under app/: ${found.join(", ")}`);
  expect(found.length).toBeGreaterThan(0);
  expect(bare, "add [overflow-clip-margin:8px] beside [content-visibility:auto]").toEqual([]);
});
