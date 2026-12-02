// 10.13 ruling 2: in a keyboard-led window a key keeps 8 px between itself and the top or foot of any
// box that scrolls it into view, so its whole ring lands inside that box: the ring reaches 4 px, and
// as much again is air. Never sideways: a line that hides what does not fit (the start chips) would
// scroll and cut its first key. jsdom has no layers or scrolling, so the rule is read from the
// stylesheet.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

const css = readFileSync(join(__dirname, "../../src/renderer/app/main-window.css"), "utf8")
  .replace(/\/\*[\s\S]*?\*\//g, "")
  // One space for any run of white space, and none inside a list's parentheses, as the formatter
  // may break a long selector list over lines.
  .replace(/\s+/g, " ")
  .replace(/\( /g, "(")
  .replace(/,? \)/g, ")");
const start = css.indexOf("@layer base {");
const base = css.slice(start, css.indexOf("} }", start));

const KEYS = `a[href], button, summary, [tabindex], input, select, textarea, [contenteditable="true"]`;
const escaped = KEYS.replace(/[[\]().*+?^$|\\]/g, "\\$&");

it("gives every key 8 px of scroll margin top and foot while the window is keyboard-led, under the ring's own rule", () => {
  expect(base).toMatch(
    new RegExp(
      `:focus-visible \\{[^}]*\\}\\s*:root\\[data-keyboard\\] :where\\(${escaped}\\) \\{\\s*scroll-margin-block: 8px;\\s*\\}`,
    ),
  );
});

it("sets no key scroll margin for a window led by the pointer", () => {
  const margins = css.match(/[^{}]*\{[^}]*scroll-margin-block: 8px;[^}]*\}/g) ?? [];
  expect(margins).toHaveLength(1);
  expect(margins[0]).toContain(":root[data-keyboard]");
});

it("gives a key no scroll margin sideways, so a line that hides what does not fit never scrolls", () => {
  expect(css).not.toMatch(/scroll-margin(-inline|-left|-right)?\s*:/);
});
