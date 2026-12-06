// A key under the keyboard wears the 2 px ink outline, so every focus outline Calendar's sheet
// draws is 2 px ink.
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

// jsdom cannot see a clip, so this pins the CSS rule; the rendered frames prove the ring.
it("the focused meeting head wears a real 2 px ink outline inside itself, and the card keeps its clip", () => {
  const head = focusRules.find(
    ({ selector }) => selector === ":root[data-keyboard] .cal-grid .meeting-head:focus-visible",
  );
  expect(head?.body).toMatch(/outline:\s*2px solid var\(--color-ink\);/);
  expect(head?.body).toMatch(/outline-offset:\s*-4px;/);
  expect(head?.body).toMatch(/border-radius:\s*var\(--radius-paper-2\);/);
  expect(head?.body).toMatch(/box-shadow:\s*inset 0 0 0 3px var\(--color-paper-2\);/);
  expect(head?.body).not.toMatch(/background/);
  const card = [...css.matchAll(/\.cal-grid \.meetings\s*\{([^{}]*)\}/g)].map(
    ([, body = ""]) => body,
  );
  expect(card.some((body) => /overflow:\s*hidden;/.test(body))).toBe(true);
  expect(card.some((body) => /overflow:\s*(?!hidden)\S/.test(body))).toBe(false);
});

it("the month's bottom-left day key rounds its ring's corner with the card", () => {
  const corner = focusRules.find(
    ({ selector }) =>
      selector ===
      ":root[data-keyboard] .cal-grid .month-days > .day:nth-last-child(7) .day-key:focus-visible",
  );
  expect(corner?.body).toMatch(/border-bottom-left-radius:\s*var\(--radius-paper-2\);/);
});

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

// Chromium shows a pointer's focus as visible once any key is pressed, so a day rule must ask for
// keyboard-led.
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
