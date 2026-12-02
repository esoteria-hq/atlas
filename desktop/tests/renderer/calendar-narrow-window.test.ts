// Calendar puts the month under the day in a small window (ESO-380). jsdom cannot lay out a
// page: this reads the sheet in order, as the browser does at a given window width, and takes
// each property's last declaration that applies.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

const css = readFileSync(
  join(__dirname, "../../src/renderer/app/calendar/calendar.css"),
  "utf8",
).replace(/\/\*[\s\S]*?\*\//g, "");

type Rule = { selector: string; body: string; maxWidth: number | null };

function rules(sheet: string): Rule[] {
  const found: Rule[] = [];
  const block =
    /@media\s*\(max-width:\s*(\d+)px\)\s*\{((?:[^{}]*\{[^{}]*\})*[^{}]*)\}|([^{};@]+)\{([^{}]*)\}/g;
  for (const [, width, inner = "", selector = "", body = ""] of sheet.matchAll(block)) {
    if (width === undefined) {
      found.push({ selector: selector.trim(), body, maxWidth: null });
      continue;
    }
    for (const [, s = "", b = ""] of inner.matchAll(/([^{};]+)\{([^{}]*)\}/g))
      found.push({ selector: s.trim(), body: b, maxWidth: Number(width) });
  }
  return found;
}

function lastDeclared(selector: string, property: string, windowWidth: number): string | undefined {
  let value: string | undefined;
  for (const rule of rules(css)) {
    if (rule.selector !== selector) continue;
    if (rule.maxWidth !== null && windowWidth > rule.maxWidth) continue;
    const match = rule.body.match(new RegExp(`(?:^|;)\\s*${property}:\\s*([^;]+);`));
    if (match?.[1]) value = match[1].trim();
  }
  return value;
}

it("at the window's smallest width the month goes under the day, a picker's size", () => {
  expect(lastDeclared(".cal-grid", "grid-template-columns", 840)).toBe("minmax(0, 1fr)");
  expect(lastDeclared(".cal-grid .month", "max-width", 840)).toBe("420px");
  expect(lastDeclared(".cal-grid .month", "position", 840)).toBe("static");
  expect(lastDeclared(".cal-grid .chosen-day", "order", 840)).toBe("-1");
});

it("in a wide window the day and the month stay side by side", () => {
  expect(lastDeclared(".cal-grid", "grid-template-columns", 1280)).toBe("minmax(0, 1fr) 316px");
  expect(lastDeclared(".cal-grid .month", "max-width", 1280)).toBeUndefined();
  expect(lastDeclared(".cal-grid .month", "position", 1280)).toBe("sticky");
});
