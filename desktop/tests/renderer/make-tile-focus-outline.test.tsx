// The keyboard's outline is drawn whole on an element skipped out of view. `content-visibility:
// auto` clips paint to the element's box; a Make tile's button and a transcript line's speaker
// button draw their outline 2 px outside it, so with no clip margin the outline was cut. Both carry
// the 8 px clip margin RailSessions' rows already carry, and every skipped element under app/ is
// held to it, with no exceptions.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMake, publish, tiles } from "./make-world";
import { NOW, calendar, openAcme, panel } from "./meeting-world";

const APP = join(__dirname, "../../src/renderer/app");
const SKIPPED = "[content-visibility:auto]";

/** The class attribute holding `at`: from its `className=` to its closing quote or brace. */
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

it("gives a tile's li the clip margin beside its content-visibility", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Plan.pptx", kind: "office" });
  publish(engine, { name: "Wide.png", kind: "image" });
  await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(2));
  for (const tile of tiles()) {
    const li = tile.closest("li");
    expect(li).toHaveClass("[content-visibility:auto]");
    expect(li).toHaveClass("[overflow-clip-margin:8px]");
  }
});

it("gives a transcript line the clip margin beside its content-visibility", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
  try {
    await openAcme(calendar(), {}, "The transcript");
    const line = within(panel("Transcript"))
      .getByText("The board wants the renewal settled.")
      .closest("p");
    expect(line).toHaveClass("[content-visibility:auto]");
    expect(line).toHaveClass("[overflow-clip-margin:8px]");
  } finally {
    vi.useRealTimers();
  }
});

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
