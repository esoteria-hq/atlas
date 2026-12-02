// The capsule's paint (FIX-SPEC-PILL P1): one set of values in capsule-tokens.css, read by every
// capsule stylesheet; none of the pre-v5 warm ink and paper or the retired cyan left; Plus Jakarta Sans
// through var(--font) only; the bar 36px with a lit rim, the orb 22px, the wave's lane 14px; no
// glass (D3: solid, never see-through) and no blurred colour.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { ORB_PX } from "../../src/renderer/app/capsule/orb/CapsuleOrb";
import { BAR_COUNT, barHeights } from "../../src/renderer/app/capsule/wave";
import { CAPSULE_LEAST_HEIGHT } from "../../src/shared/capsule-place";

const DIR = join(__dirname, "../../src/renderer/app/capsule");
const sheets = readdirSync(DIR)
  // The capsule's own sheets (a stray Finder or iCloud copy, "exit 2.css", isn't one).
  .filter((name) => /^[\w.-]+\.css$/.test(name))
  .map((name) => ({ name, css: readFileSync(join(DIR, name), "utf8") }));
const all = sheets.map((each) => each.css).join("\n");
/** One capsule stylesheet's text. */
function css(name: string): string {
  const found = sheets.find((each) => each.name === name);
  if (!found) throw new Error(`no ${name}`);
  return found.css;
}

/** The declarations of the first rule whose selector list is exactly `selector`. */
function rule(css: string, selector: string): string {
  const at = css.indexOf(`\n${selector} {`);
  if (at < 0) throw new Error(`no rule ${selector}`);
  return css.slice(at, css.indexOf("}", at));
}

describe("the capsule's paint", () => {
  it("keeps none of the old palette", () => {
    for (const old of ["16150f", "fbfaf6", "22, 21, 15", "251, 250, 246", "0b6273", "ece9e1"])
      expect(all, old).not.toContain(old);
  });

  it("defines its values once, on the capsule's own page", () => {
    const tokens = sheets.find((each) => each.name === "capsule-tokens.css")?.css ?? "";
    for (const token of ["--void: #09090d", "--chalk: #f3f2f4", "--ink: #121117", "--font:"])
      expect(tokens).toContain(token);
    const capsule = readFileSync(join(DIR, "Capsule.tsx"), "utf8");
    expect(capsule.indexOf('"./capsule-tokens.css"')).toBeLessThan(
      capsule.indexOf('"./capsule.css"'),
    );
  });

  it("sets every face through var(--font), and nothing under 12px", () => {
    for (const { name, css } of sheets) {
      // The @font-face rules name the face; every rule that sets type reads it.
      const rules = css.replace(/@font-face\s*\{[^}]*\}/g, "");
      for (const family of rules.match(/font-family:[^;]+;/g) ?? [])
        expect(family, name).toMatch(/var\(--font\)|ui-monospace/);
      for (const font of css.match(/(?<![-\w])font:[^;]+;/g) ?? [])
        expect(font, name).toContain("var(--font)");
      for (const size of css.match(/font-size:\s*([\d.]+)px/g) ?? [])
        expect(
          Number(size.replace(/\D+([\d.]+)px/, "$1")),
          `${name} ${size}`,
        ).toBeGreaterThanOrEqual(12);
    }
    expect(rule(css("sheet.css"), ".sheet-invite")).toContain("font: 400 12px/18px var(--font)");
  });

  it("draws the bar 36px tall with a lit rim, the orb 22px and the wave in a 14px lane", () => {
    const pill = rule(css("capsule.css"), ".capsule");
    expect(pill).toContain("height: 36px;");
    expect(pill).toContain("border-radius: 18px;");
    expect(pill).toContain("padding: 0 14px 0 7px;");
    expect(pill).toContain("--mark-pad: 13px;");
    // P30: the rim holds 3:1 on black and the editor on every side, not only on top.
    expect(pill).toContain("inset 0 0 0 1px rgba(237, 235, 240, 0.46)");
    expect(pill).toContain("inset 0 1px 0 rgba(237, 235, 240, 0.5)");
    expect(ORB_PX).toBe(22);
    expect(BAR_COUNT).toBe(14);
    expect(Math.max(...barHeights(1))).toBe(14);
    expect(CAPSULE_LEAST_HEIGHT).toBe(36 + 40 + 38);
  });

  it("starts its exit from wherever the bar rests, so the first frame doesn't jump", () => {
    const exit = css("exit.css");
    const furl = exit.slice(exit.indexOf("@keyframes capsule-furl"));
    // Only where it ends: the first frame is the resting frame, whatever the view.
    expect(furl.slice(0, furl.indexOf("}\n}"))).not.toContain("from");
  });

  it("is solid: no glass, and light never a blurred colour", () => {
    expect(all).not.toMatch(/backdrop-filter|vibrancy/);
    // A blur radius is a box-shadow's third length; only ink or void may be blurred.
    for (const shadow of all.match(/box-shadow:[^;]+;/g) ?? [])
      for (const layer of shadow.replace(/^box-shadow:/, "").split(/,(?![^(]*\))/)) {
        const lengths = layer.match(/-?[\d.]+px/g) ?? [];
        if (lengths.length >= 3 && parseFloat(lengths[2] ?? "0") > 0)
          expect(layer, layer).toMatch(/rgba\((18, 17, 23|9, 9, 13),/);
      }
    expect(all).not.toContain("7df9ff");
  });

  it("gives every surface, key and keycap an edge in forced colours, and full dots in more contrast", () => {
    const v5 = css("capsule-v5.css");
    const forced = v5.slice(v5.indexOf("@media (forced-colors: active)"));
    for (const selector of [
      ".capsule,",
      ".sheet {",
      ".sheet-key,",
      ".sheet-key-words,",
      ".sheet-chip,",
      ".sheet-act,",
      ".sheet-cap,",
      ".capsule-key,",
      ".capsule-cap {",
    ])
      expect(forced, selector).toContain(selector);
    const more = v5.slice(
      v5.indexOf("@media (prefers-contrast: more)"),
      v5.indexOf("@media (forced-colors"),
    );
    expect(more).toMatch(/\.capsule\[data-going\]::before,[\s\S]*?opacity: 1;\s*animation: none;/);
    expect(more).toContain("box-shadow: inset 0 0 0 1px rgba(18, 17, 23, 0.6)");
  });
});

describe("the lit sheet (R5, RULINGS-PILL merge ruling 2026-11-10)", () => {
  it("breathes three times as the card arrives, then holds: never an endless breath", () => {
    const v5 = css("capsule-v5.css");
    expect(rule(v5, ".sheet-light::before,\n.sheet-light::after")).toContain(
      "animation: capsule-breathe 3.6s var(--ease) 3;",
    );
    // No rule naming .sheet-light runs an animation forever.
    for (const [, selectors, body] of v5.matchAll(/([^{}]*)\{([^{}]*)\}/g))
      if (/\.sheet-light/.test(selectors ?? "")) expect(body).not.toMatch(/infinite/);
  });
});

describe("the held answer is opaque (P29)", () => {
  it("stays chalk and whole under a follow-up, its words muted, its shadow the ring and a lift", () => {
    const sheet = css("sheet.css");
    const held = rule(sheet, ".sheet[data-held]");
    expect(held).not.toMatch(/opacity/);
    expect(held).toContain(
      "box-shadow:\n    0 0 0 1px rgba(18, 17, 23, 0.14),\n    0 2px 10px rgba(18, 17, 23, 0.1);",
    );
    expect(rule(sheet, ".sheet[data-held] .sheet-text")).toContain("color: var(--muted);");
    const more = css("capsule-v5.css").slice(
      css("capsule-v5.css").indexOf("@media (prefers-contrast: more)"),
    );
    expect(more).toMatch(/\.sheet\[data-held\] \.sheet-text \{\s*color: #3f3d46;/);
  });
});

describe("the rim (P30)", () => {
  it("is one value everywhere, 0.72 and 0.8 under more contrast", () => {
    expect(all).not.toContain("rgba(237, 235, 240, 0.34)");
    const v5 = css("capsule-v5.css");
    const more = v5.slice(v5.indexOf("@media (prefers-contrast: more)"));
    expect(more).toContain("inset 0 0 0 1px rgba(237, 235, 240, 0.72)");
    expect(more).toContain("inset 0 1px 0 rgba(237, 235, 240, 0.8)");
    // The check-in and every notice wear the bar's own rim: no second rim value anywhere.
    expect(css("meeting.css")).not.toMatch(/box-shadow:\s*inset 0 0 0 1px rgba\(237, 235, 240/);
  });
});

describe("the light, one table (P31, P-R198)", () => {
  const v5 = () => css("capsule-v5.css");
  /** The rule whose selector list is `selector` alone (not one entry of a longer list). */
  const alone = (text: string, selector: string): string => {
    let at = text.indexOf(`\n${selector} {`);
    while (at >= 0 && text.slice(0, at).trimEnd().endsWith(","))
      at = text.indexOf(`\n${selector} {`, at + 1);
    if (at < 0) throw new Error(`no rule ${selector}`);
    return text.slice(at, text.indexOf("}", at));
  };

  it("has no haze: every dot sits on its own seat", () => {
    expect(all).not.toContain("--halo-ground");
    expect(all).not.toMatch(/closest-side, rgba\(9, 9, 13, 0\.28\)/);
    const bar = alone(v5(), ".capsule::before");
    expect(bar).toContain("radial-gradient(circle, var(--halo-near) 1.4px, transparent 1.9px)");
    expect(bar).toContain("radial-gradient(circle, var(--seat-near) 2.4px, transparent 2.9px)");
    const far = alone(v5(), ".capsule::after");
    expect(far).toContain("radial-gradient(circle, var(--halo-far) 1px, transparent 1.4px)");
    expect(far).toContain("radial-gradient(circle, var(--seat-far) 2px, transparent 2.4px)");
  });

  it("plum only while working, chalk only on the done beat; an answer and questions unlit", () => {
    const selectors = [...v5().matchAll(/([^{}]*)\{([^{}]*)\}/g)]
      .map(([, s = ""]) => s.trim())
      .filter((s) => s.includes(".capsule"));
    expect(selectors.filter((s) => /data-view="(answer|questions)"/.test(s))).toEqual([]);
    expect(
      rule(v5(), '.capsule[data-view="done"]::before,\n.capsule[data-view="done"]::after'),
    ).toContain("opacity: 1;");
  });

  it("lights a drafted card with no dollar, and the done beat, with paired ink and chalk dots and no seat (REVIEW-FINAL 5)", () => {
    const NEAR =
      "radial-gradient(circle, rgba(18, 17, 23, 0.9) 1.4px, transparent 1.9px), radial-gradient(circle, rgba(237, 235, 240, 0.95) 1.4px, transparent 1.9px)";
    const FAR =
      "radial-gradient(circle, rgba(18, 17, 23, 0.6) 1px, transparent 1.4px), radial-gradient(circle, rgba(237, 235, 240, 0.65) 1px, transparent 1.4px)";
    const flat = (text: string) => text.replace(/\s+/g, " ");
    for (const at of ['.capsule[data-view="done"]', '.sheet-wrap[data-lit="ink"] .sheet-light']) {
      const near = flat(alone(v5(), `${at}::before`));
      const far = flat(alone(v5(), `${at}::after`));
      expect(near, at).toContain(`background-image: ${NEAR};`);
      expect(far, at).toContain(`background-image: ${FAR};`);
      for (const layer of [near, far]) {
        expect(layer, at).toContain("background-size: 7px 7px;");
        expect(layer, at).toContain("background-position: 0 0, 3.5px 3.5px;");
        expect(layer, at).not.toContain("--seat");
      }
    }
    expect(rule(v5(), '.sheet-wrap[data-lit="grow"] .sheet-light')).toContain(
      "--halo-near: rgba(108, 133, 255, 0.95);",
    );
    expect(rule(v5(), '.sheet-wrap[data-lit="grow"] .sheet-light')).toContain(
      "--seat-near: rgba(9, 9, 13, 0.35);",
    );
    expect(v5()).not.toMatch(/\.sheet-light \{[^}]*169, 112, 182/);
  });

  it("anchors the sheet's light at the sheet's edge, strongest where it leaves the sheet", () => {
    const near = alone(v5(), ".sheet-light::before");
    expect(near).toContain("inset: -24px -32px;");
    expect(near).toContain(
      "linear-gradient(90deg, transparent, #000 32px, #000 calc(100% - 32px), transparent)",
    );
    expect(near).toContain("mask-composite: intersect;");
    expect(near).toContain("-webkit-mask-composite: source-in;");
    const far = alone(v5(), ".sheet-light::after");
    expect(far).toContain("inset: -36px -52px;");
    expect(far).toContain(
      "linear-gradient(180deg, transparent, #000 36px, #000 calc(100% - 36px), transparent)",
    );
  });
});

describe("the check-in (P35)", () => {
  it("is the bar's own height, its minute a 1px vermilion line along the bar's foot", () => {
    const meeting = css("meeting.css");
    const bar = rule(meeting, '.capsule[data-view="meeting-check-in"]');
    expect(bar).toContain("height: 36px;");
    expect(bar).not.toContain("44px");
    const line = rule(meeting, ".time-left[data-bar-hairline]");
    expect(line).toContain("height: 1px;");
    expect(line).toContain("bottom: 0;");
    expect(rule(meeting, ".time-left[data-bar-hairline] .time-left-run")).toContain(
      "background: var(--vermilion);",
    );
  });
});

describe("the capsule's keys are the window's keys (P-R197, as amended at checkpoint 35)", () => {
  const paper = readFileSync(join(__dirname, "../../src/renderer/components/ui/paper.css"), "utf8");
  /** A --btn-* value from paper.css, its edge variables written out. */
  const btn = (name: string): string => {
    const value = new RegExp(`--${name}:([^;]+);`).exec(paper)?.[1] ?? "";
    const edges: Record<string, string> = {};
    for (const edge of ["btn-edge", "btn-edge-h", "btn-edge-a"])
      edges[edge] = new RegExp(`--${edge}:([^;]+);`).exec(paper)?.[1]?.trim() ?? "";
    return value
      .replace(/var\(--(btn-edge(?:-[ha])?)\)/g, (_, edge: string) => edges[edge] ?? "")
      .replace(/\s+/g, " ")
      .trim();
  };
  const flat = (text: string) => text.replace(/\s+/g, " ").trim();

  it("draws an unlit card's yes as the window's quiet key, values equal to paper.css's", () => {
    const sheet = css("sheet.css");
    const quiet = rule(sheet, ".sheet-act[data-quiet]");
    expect(quiet).toContain("background: #fff;");
    expect(quiet).toContain("color: #3f3d46;");
    expect(flat(quiet)).toContain(`box-shadow: ${btn("btn-paper")};`);
    expect(flat(rule(sheet, ".sheet-act[data-quiet]:not(:disabled):active"))).toContain(
      `box-shadow: ${btn("btn-paper-a")};`,
    );
    expect(rule(sheet, ".sheet-act[data-quiet]:not(:disabled):active")).toContain(
      "background: #f0eff3;",
    );
    expect(flat(sheet)).toContain(`box-shadow: ${btn("btn-paper-h")};`);
  });

  it("draws a text key as the window's ghost key: no fill and no edge at rest", () => {
    const words = rule(css("sheet.css"), ".sheet-key-words");
    expect(words).toContain("background: transparent;");
    expect(words).toContain("box-shadow: none;");
    expect(words).toContain("color: rgba(18, 17, 23, 0.8);");
    expect(css("sheet.css")).toMatch(
      /\.sheet-key-words:not\(:disabled\):hover[^{]*\{[^}]*background: rgba\(18, 17, 23, 0\.05\)/,
    );
    expect(css("sheet.css")).toMatch(
      /\.sheet-key-words:not\(:disabled\):active[^{]*\{[^}]*background: rgba\(18, 17, 23, 0\.09\)/,
    );
  });
});

describe("radii, written down (P41)", () => {
  it("are 18 (bar, sheet), 999 (keys, chips), 5 (keycaps, inline code), 8 (code block), 1 (lines)", () => {
    const found = new Set<string>();
    for (const { css: text } of sheets)
      for (const [, value] of text.matchAll(/border-radius:\s*([^;]+);/g)) found.add(`${value}`);
    // Circles (dots, faces) are 50%; the wave's bars (2px) and the offer's icon tile (9px) are
    // drawn marks, not surfaces, and are named here rather than left to drift.
    expect([...found].sort()).toEqual(
      ["18px", "1px", "2px", "50%", "5px", "8px", "999px", "9px"].sort(),
    );
    expect(rule(css("sheet-markdown.css"), ".sheet-md code")).toContain("border-radius: 5px;");
    expect(rule(css("meeting.css"), ".time-left")).toContain("border-radius: 1px;");
  });
});

describe("the scroll cue (P40)", () => {
  it("is a mask on the body's last 20px, only while there is more", () => {
    expect(rule(css("sheet.css"), ".sheet-body[data-more]")).toContain(
      "mask-image: linear-gradient(#000 calc(100% - 20px), transparent);",
    );
  });
});

describe("keycaps (P46)", () => {
  it("are 12px everywhere in the capsule", () => {
    expect(rule(css("capsule.css"), ".capsule-cap")).toContain("font: 500 12px/1 var(--font);");
    expect(rule(css("sheet.css"), ".sheet-cap")).toContain("font: 500 12px/1 var(--font);");
  });
});
