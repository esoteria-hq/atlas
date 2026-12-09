// The window paints no dot-matrix halo behind cards; only the floating capsule keeps its halo, and
// Atlas working's words still stop breathing after three rounds.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(
  join(__dirname, "../../src/renderer/components/ui/paper.css"),
  "utf8",
).replace(/\/\*[\s\S]*?\*\//g, "");

const rulesNaming = (name: string): { selector: string; body: string }[] =>
  [...css.matchAll(/([^{};]+)\{([^{}]*)\}/g)]
    .map(([, selector = "", body = ""]) => ({ selector: selector.trim(), body }))
    .filter(({ selector }) => selector.includes(name));

describe("the window's dot halo is removed and working words stop breathing", () => {
  it("paper.css defines no .dotlight visual rules or radial-gradient dot layers", () => {
    expect(rulesNaming(".dotlight")).toEqual([]);
    expect(css).not.toMatch(/dotlight-near|dotlight-far|--dl\b|radial-gradient/);
  });

  it("no .working rule animates without end", () => {
    for (const rule of rulesNaming(".working")) expect(rule.body).not.toMatch(/infinite/);
  });

  it("Atlas working's words breathe three times", () => {
    const working = rulesNaming(".working").find((r) => /paper-breathe-text/.test(r.body));
    expect(working?.body).toMatch(/animation:\s*paper-breathe-text 2\.4s var\(--ease-paper\) 3;/);
  });
});
