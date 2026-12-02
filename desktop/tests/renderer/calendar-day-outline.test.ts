// D-b7 (VERIFY-R5b; R122): a key under the keyboard wears the 2 px ink outline. Calendar's day
// cell drew 1.5 px, so the first ArrowDown on a calendar landed on a thinner mark than every
// other key. Every focus outline Calendar's own sheet draws is 2 px ink.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

const css = readFileSync(
  join(__dirname, "../../src/renderer/app/calendar/calendar.css"),
  "utf8",
).replace(/\/\*[\s\S]*?\*\//g, "");

const focusRules = [...css.matchAll(/([^{};]+)\{([^{}]*)\}/g)]
  .map(([, selector = "", body = ""]) => ({ selector: selector.trim(), body }))
  .filter(({ selector }) => selector.includes(":focus-visible"));

it("the focused day key is outlined 2 px in ink", () => {
  const day = focusRules.find(
    ({ selector }) => selector === ":root[data-keyboard] .cal-grid .day-key:focus-visible",
  );
  expect(day?.body).toMatch(/outline:\s*2px solid var\(--color-ink\);/);
});

// DESIGN-ROUND-START-TILES 10.10: the meeting's card clips (`overflow: hidden`), and the window's ring
// lies outside the focused head, so the card cut it to one edge or none. The head wears the ring
// turned inward instead: 2 px of the card's white, then 2 px of ink, its corner the card's 16 px
// less the gap. jsdom cannot see a clip: this pins the rule, the rendered frames prove the ring.
it("the focused meeting head wears a real 2 px ink outline inside itself, and the card keeps its clip", () => {
  const head = focusRules.find(
    ({ selector }) => selector === ":root[data-keyboard] .cal-grid .meeting-head:focus-visible",
  );
  expect(head?.body).toMatch(/outline:\s*2px solid var\(--color-ink\);/);
  expect(head?.body).toMatch(/outline-offset:\s*-4px;/);
  expect(head?.body).toMatch(/border-radius:\s*var\(--radius-paper-2\);/);
  // 10.11 ruling 1: the gap outside the ink stays the card's white under the pointer's tint too.
  expect(head?.body).toMatch(/box-shadow:\s*inset 0 0 0 3px var\(--color-paper-2\);/);
  expect(head?.body).not.toMatch(/background/);
  const card = [...css.matchAll(/\.cal-grid \.meetings\s*\{([^{}]*)\}/g)].map(
    ([, body = ""]) => body,
  );
  expect(card.some((body) => /overflow:\s*hidden;/.test(body))).toBe(true);
  expect(card.some((body) => /overflow:\s*(?!hidden)\S/.test(body))).toBe(false);
});

// 10.10: the month clips at 16 px too, and its bottom-left day (an in-month day in some months) wore
// its ring's corner at 6 px, so the card's curve cut it. That corner takes the card's 16 px.
it("the month's bottom-left day key rounds its ring's corner with the card", () => {
  const corner = focusRules.find(
    ({ selector }) =>
      selector ===
      ":root[data-keyboard] .cal-grid .month-days > .day:nth-last-child(7) .day-key:focus-visible",
  );
  expect(corner?.body).toMatch(/border-bottom-left-radius:\s*var\(--radius-paper-2\);/);
});

// 10.11 ruling 3: there, while its key has keyboard focus, the chosen day's box (3 px inside the
// cell) turns its bottom-left corner at the card's corner less that inset, so box, ring and card
// share one centre; at 10 px it met the ring's 14 px arc in a dark wedge.
it("the chosen bottom-left day's box rounds with the card while its key has focus", () => {
  const box = [...css.matchAll(/([^{};]+)\{([^{}]*)\}/g)]
    .map(([, selector = "", body = ""]) => ({
      selector: selector.trim().replace(/\s+/g, " "),
      body,
    }))
    .find(
      ({ selector }) =>
        selector ===
        ":root[data-keyboard] .cal-grid .month-days > .day.chosen:nth-last-child(7):has(> .day-key:focus-visible)::after",
    );
  expect(box?.body).toMatch(
    /border-bottom-left-radius:\s*calc\(var\(--radius-paper-2\) - 3px\) !important;/,
  );
  expect(box?.body).not.toMatch(/border-(top|bottom-right)|border-radius:/);
});

// 10.11, ruling 3 carried to today's box: the same shape in grey, so the same corner, same condition.
it("today's box on the bottom-left day rounds with the card while its key has focus", () => {
  const box = [...css.matchAll(/([^{};]+)\{([^{}]*)\}/g)]
    .map(([, selector = "", body = ""]) => ({
      selector: selector.trim().replace(/\s+/g, " "),
      body,
    }))
    .find(
      ({ selector }) =>
        selector ===
        ":root[data-keyboard] .cal-grid .month-days > .day.today:not(.chosen):nth-last-child(7):has(> .day-key:focus-visible)::after",
    );
  expect(box?.body).toMatch(/border-bottom-left-radius:\s*calc\(var\(--radius-paper-2\) - 3px\);/);
  expect(box?.body).not.toMatch(/border-(top|bottom-right)|border-radius:/);
});

it("no focus outline in Calendar's sheet is thinner than 2 px", () => {
  for (const { body } of focusRules)
    for (const [, width] of body.matchAll(/outline:\s*([\d.]+)px/g))
      expect(Number(width)).toBeGreaterThanOrEqual(2);
});

// Q30: the day key's ring, and every corner that turns with it, show only while the window is
// keyboard-led. Chromium calls a pointer's focus visible once any key is pressed (Escape after a
// pointer press), and a day rule that did not ask drew the ring the window's own rule hides.
it("no rule sets an outline or a corner on a focused day key unless the window is keyboard-led", () => {
  const rules = [...css.matchAll(/([^{};]+)\{([^{}]*)\}/g)].flatMap(
    ([, selector = "", body = ""]) =>
      selector.split(",").map((part) => ({ selector: part.trim().replace(/\s+/g, " "), body })),
  );
  const ringing = rules.filter(
    ({ selector, body }) =>
      selector.includes(".day-key:focus-visible") && /outline|border-[a-z-]*radius/.test(body),
  );
  expect(ringing.length).toBeGreaterThanOrEqual(4);
  expect(ringing.filter(({ selector }) => !selector.startsWith(":root[data-keyboard] "))).toEqual(
    [],
  );
});
