// R112: the window's lit card brightens three times as it lights (two and a half rounds of 3.2 s),
// then holds at its brightest; Atlas working's words breathe three times, then hold. Main's
// shipped values: nothing in the window glows without end while a card waits.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(
  join(__dirname, "../../src/renderer/components/ui/paper.css"),
  "utf8",
).replace(/\/\*[\s\S]*?\*\//g, "");

/** Each rule whose selector names `name`, as `selector { body }`, innermost blocks only. */
const rulesNaming = (name: string): { selector: string; body: string }[] =>
  [...css.matchAll(/([^{};]+)\{([^{}]*)\}/g)]
    .map(([, selector = "", body = ""]) => ({ selector: selector.trim(), body }))
    .filter(({ selector }) => selector.includes(name));

describe("the lit card and the working words stop breathing (R112)", () => {
  it("no .dotlight or .working rule animates without end", () => {
    for (const name of [".dotlight", ".working"])
      for (const rule of rulesNaming(name)) expect(rule.body).not.toMatch(/infinite/);
  });

  it("the two dot-light layers play two and a half rounds and hold", () => {
    const near = rulesNaming(".dotlight::before").find((r) => /dotlight-near/.test(r.body));
    const far = rulesNaming(".dotlight::after").find((r) => /dotlight-far/.test(r.body));
    expect(near?.body).toMatch(
      /animation:\s*dotlight-near 3\.2s var\(--ease-paper\) 2\.5 forwards;/,
    );
    expect(far?.body).toMatch(/animation:\s*dotlight-far 3\.2s var\(--ease-paper\) 2\.5 forwards;/);
  });

  it("a light come back to is drawn at the held frame, with no breath (change 4)", () => {
    const near = rulesNaming(".dotlight-held::before")[0]?.body ?? "";
    const far = rulesNaming(".dotlight-held::after")[0]?.body ?? "";
    expect(near).toMatch(/animation:\s*none/);
    expect(near).toMatch(/opacity:\s*var\(--dl-near-held\)/);
    expect(far).toMatch(/opacity:\s*var\(--dl-far-held\)/);
    // One definition: the breath ends on the same values.
    const dot = rulesNaming(".dotlight").find((r) => r.selector === ".dotlight")?.body ?? "";
    expect(dot).toMatch(/--dl-near-held:\s*1;/);
    expect(dot).toMatch(/--dl-far-held:\s*0\.3;/);
    expect(css).toMatch(/50% \{\s*opacity: var\(--dl-near-held\);/);
  });

  it("R123: a lit card at rest takes its book, ink with no dollar; plum is only for working", () => {
    const dot = rulesNaming(".dotlight").find((r) => r.selector === ".dotlight")?.body ?? "";
    expect(dot).toMatch(/--dl:\s*18, 17, 23;/);
    const plum = rulesNaming(".dotlight").filter((r) => /--dl:\s*91, 42, 99/.test(r.body));
    expect(plum.map((r) => r.selector)).toEqual([".dotlight-working"]);
  });

  it("under Reduce Motion the light is still at the held frame, and the Compose key still brightens it (change 3)", () => {
    const reduced = css.slice(css.indexOf("@media (prefers-reduced-motion: reduce)"));
    expect(reduced).toMatch(
      /\.dotlight::before\s*\{\s*animation: none;\s*opacity: var\(--dl-near-held\);/,
    );
    expect(reduced).toMatch(
      /\.dotlight::after\s*\{\s*animation: none;\s*opacity: var\(--dl-far-held\);/,
    );
    const pressing = rulesNaming("[data-pressing] .dotlight::after")[0]?.body ?? "";
    expect(pressing).toMatch(/opacity: 1;/);
  });

  it("Atlas working's words breathe three times", () => {
    const working = rulesNaming(".working").find((r) => /paper-breathe-text/.test(r.body));
    expect(working?.body).toMatch(/animation:\s*paper-breathe-text 2\.4s var\(--ease-paper\) 3;/);
  });
});
