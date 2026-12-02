// Routine templates read in a short line or two on New routine, never Atlas's whole instruction,
// which picking one still hands to Atlas (the user, 2026-11-06: the list was too much to read).
import { describe, expect, it } from "vitest";
import { TEMPLATES } from "../../src/renderer/app/routines/routine-templates";

describe("routine templates", () => {
  it("offers the sales routines a user switches on with a pick", () => {
    expect(TEMPLATES.map((template) => template.name)).toEqual(
      expect.arrayContaining([
        "Overnight prospecting",
        "Account news",
        "Manager 1:1 prep",
        "Companies to contact this week",
      ]),
    );
  });

  it.each(TEMPLATES.map((template) => [template.name, template] as const))(
    "%s says what it does in under three lines, apart from its instruction",
    (_name, template) => {
      expect(template.description.length).toBeGreaterThan(0);
      expect(template.description.length).toBeLessThan(150);
      expect(template.sentence).not.toBe(template.description);
      expect(template.sentence.length).toBeGreaterThan(template.description.length);
    },
  );
});
