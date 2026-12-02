// The places (FIX-SPEC-R6 S2) and the Go keys (S3): the work group is the drawn areas (all five,
// R208), a sixth drawn area brings a More row, an area not drawn is in no list a user can reach,
// and each key is fixed by the table's order so it never moves.
import { describe, expect, it } from "vitest";
import {
  DAY,
  EVERY_PAGE,
  GO_KEYS,
  GO_MENU,
  KEEPS_ITS_PLACE,
  PAGES,
  RECORDS,
  WORK,
  workRows,
} from "../../src/renderer/app/shell/nav";
import { FIXED_GO } from "../../src/preload/bridge";
import { AREAS, type Area, isAreaId } from "../../src/renderer/app/work/areas";

const area = (id: string, rail = true): Area => ({
  ...(AREAS[1] as Area),
  id: id as Area["id"],
  label: id,
  rail,
});

describe("the rail's groups", () => {
  it("are the day, the five areas, then the records", () => {
    expect(DAY.map((p) => p.label)).toEqual(["Home", "Needs you"]);
    expect(WORK.map((p) => p.label)).toEqual([
      "Make",
      "Sales",
      "Marketing",
      "Finance",
      "Operations",
    ]);
    expect(RECORDS.map((p) => p.label)).toEqual(["Calendar", "Rolodex", "Routines"]);
    expect(PAGES.map((p) => p.label)).toEqual([
      "Home",
      "Needs you",
      "Make",
      "Sales",
      "Marketing",
      "Finance",
      "Operations",
      "Calendar",
      "Rolodex",
      "Routines",
    ]);
  });

  it("draws every area in table order once all five are drawn, and no More row", () => {
    const rows = workRows(AREAS.map((each) => ({ ...each, rail: true })));
    expect(rows.map((r) => r.section)).toEqual([
      "make",
      "sales",
      "marketing",
      "finance",
      "operations",
    ]);
  });

  it("draws five work rows and More with six drawn areas", () => {
    const six = ["a", "b", "c", "d", "e", "f"].map((id) => area(id));
    const rows = workRows(six);
    expect(rows.map((r) => r.section)).toEqual(["a", "b", "c", "d", "e", "work"]);
    expect(rows.at(-1)?.label).toBe("More");
  });

  it("keeps Make's place while a piece is open", () => {
    expect(KEEPS_ITS_PLACE).toContain("make");
  });
});

describe("an area not drawn is reachable from nowhere", () => {
  // ⌘K's pages, the shell's phrases, chat links and a reload's places all read EVERY_PAGE.
  it("every drawn area is among the pages ⌘K, the phrases, the links and a reload know", () => {
    const sections = EVERY_PAGE.map((p) => p.section as string);
    expect(sections).toEqual(
      expect.arrayContaining(["make", "sales", "marketing", "finance", "operations"]),
    );
    expect(sections).not.toContain("work");
  });

  it("keeps a key for every area, drawn or not, so no key moves", () => {
    expect(GO_KEYS.every((k) => k.drawn)).toBe(true);
    expect(GO_KEYS.map((k) => k.key)).toEqual(["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"]);
  });
});

describe("the Go keys", () => {
  it("run ⌘1 to ⌘0 over the day, all five areas and the records", () => {
    expect(GO_KEYS.map((k) => [k.section, k.key])).toEqual([
      ["home", "1"],
      ["approvals", "2"],
      ["make", "3"],
      ["sales", "4"],
      ["marketing", "5"],
      ["finance", "6"],
      ["operations", "7"],
      ["calendar", "8"],
      ["rolodex", "9"],
      ["routines", "0"],
    ]);
  });

  it("give the menu each drawn page with its rail word", () => {
    expect(GO_MENU.map((g) => `${g.key} ${g.label}`)).toEqual([
      "1 Home",
      "2 Needs you",
      "3 Make",
      "4 Sales",
      "5 Marketing",
      "6 Finance",
      "7 Operations",
      "8 Calendar",
      "9 Rolodex",
      "0 Routines",
    ]);
  });

  it("less its areas, equal the menu's list from launch (R199), so the two cannot drift", () => {
    expect(GO_MENU.filter((g) => !isAreaId(g.page))).toEqual(FIXED_GO);
  });
});
