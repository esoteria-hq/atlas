// The window's lit card brightens three times as it lights, then holds at its brightest.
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

describe("the lit card and the working words stop breathing", () => {
  it("no .dotlight or .working rule animates without end", () => {
    for (const name of [".dotlight", ".working"])
      for (const rule of rulesNaming(name)) expect(rule.body).not.toMatch(/infinite/);
  });

  it("a lit card uses a crisp shadow ring with no bleeding dot-cloud pseudo-elements", () => {
    expect(rulesNaming(".dotlight::before")).toHaveLength(0);
    expect(rulesNaming(".dotlight::after")).toHaveLength(0);
    const dot = rulesNaming(".dotlight").find((r) => r.selector === ".dotlight")?.body ?? "";
    expect(dot).toMatch(/box-shadow:/);
  });

  it("a lit card at rest takes its book, ink with no dollar; plum is only for working", () => {
    const dot = rulesNaming(".dotlight").find((r) => r.selector === ".dotlight")?.body ?? "";
    expect(dot).toMatch(/--dl:\s*18, 17, 23;/);
    const plum = rulesNaming(".dotlight").filter((r) => /--dl:\s*91, 42, 99/.test(r.body));
    expect(plum.map((r) => r.selector)).toEqual([".dotlight-working"]);
  });

  it("the Compose key still brightens the lit card's ring", () => {
    const pressing = rulesNaming("[data-pressing] .dotlight")[0]?.body ?? "";
    expect(pressing).toMatch(/box-shadow:/);
  });

  it("Atlas working's words breathe three times", () => {
    const working = rulesNaming(".working").find((r) => /paper-breathe-text/.test(r.body));
    expect(working?.body).toMatch(/animation:\s*paper-breathe-text 2\.4s var\(--ease-paper\) 3;/);
  });
});
