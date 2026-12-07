// Calendar puts the month under the day in a small window.
// jsdom cannot lay out a page, so this reads the sheet's rules in order for a given width.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

const css = readFileSync(
  join(__dirname, "../../src/renderer/app/calendar/calendar.css"),
  "utf8",
).replace(/\/\*[\s\S]*?\*\//g, "");

type Rule = {
  selector: string;
  body: string;
  applies: (windowWidth: number) => boolean;
};

const always = () => true;

function widthsOf(query: string): ((windowWidth: number) => boolean) | null {
  const at = (pattern: RegExp) => Number(pattern.exec(query)?.[1]);
  if (/\(max-width:\s*\d+px\)/.test(query)) return (w) => w <= at(/max-width:\s*(\d+)px/);
  if (/\(width\s*<=\s*\d+px\)/.test(query)) return (w) => w <= at(/width\s*<=\s*(\d+)px/);
  if (/\(width\s*>\s*\d+px\)/.test(query)) return (w) => w > at(/width\s*>\s*(\d+)px/);
  return null;
}

function rules(sheet: string): Rule[] {
  const found: Rule[] = [];
  const block = /@media\s*([^{]+)\{((?:[^{}]*\{[^{}]*\})*[^{}]*)\}|([^{};@]+)\{([^{}]*)\}/g;
  for (const [, query, inner = "", selector = "", body = ""] of sheet.matchAll(block)) {
    if (query === undefined) {
      found.push({ selector: selector.trim(), body, applies: always });
      continue;
    }
    const applies = widthsOf(query);
    if (applies === null) continue;
    for (const [, s = "", b = ""] of inner.matchAll(/([^{};]+)\{([^{}]*)\}/g))
      found.push({ selector: s.trim(), body: b, applies });
  }
  return found;
}

function lastDeclared(
  selector: string,
  property: string,
  windowWidth: number,
  read: "as written" | "backwards" = "as written",
): string | undefined {
  let value: string | undefined;
  const inOrder = rules(css);
  for (const rule of read === "as written" ? inOrder : inOrder.reverse()) {
    if (rule.selector !== selector || !rule.applies(windowWidth)) continue;
    const match = rule.body.match(new RegExp(`(?:^|;)\\s*${property}:\\s*([^;]+);`));
    if (match?.[1]) value = match[1].trim();
  }
  return value;
}

it("at the window's smallest width the month goes under the day, a picker's size", () => {
  expect(lastDeclared(".cal-grid", "grid-template-columns", 840)).toBe("minmax(0, 1fr)");
  expect(lastDeclared(".cal-grid .month", "max-width", 840)).toBe("420px");
  expect(lastDeclared(".cal-grid .month", "position", 840) ?? "static").toBe("static");
  expect(lastDeclared(".cal-grid .chosen-day", "order", 840)).toBe("-1");
});

it("in a wide window the day and the month stay side by side", () => {
  expect(lastDeclared(".cal-grid", "grid-template-columns", 1280)).toBe("minmax(0, 1fr) 316px");
  expect(lastDeclared(".cal-grid .month", "max-width", 1280)).toBeUndefined();
  expect(lastDeclared(".cal-grid .month", "position", 1280)).toBe("sticky");
});

it("lays out the same whichever order its rules come in", () => {
  for (const width of [840, 980, 981, 1280])
    for (const [selector, property] of [
      [".cal-grid", "grid-template-columns"],
      [".cal-grid .month", "position"],
      [".cal-grid .month", "max-width"],
    ] as const)
      expect(
        lastDeclared(selector, property, width, "backwards"),
        `${selector} ${property} at ${width}px`,
      ).toBe(lastDeclared(selector, property, width));
});
