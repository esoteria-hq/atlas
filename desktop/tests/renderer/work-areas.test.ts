// The areas table (FIX-SPEC-R6 S1; FIX-SPEC-AREAS 8.2, RULINGS-AREAS S-6): five areas, all drawn,
// every starter well formed with a kind its area lists and an `acts` flag, the seven that act in
// another app marked, and `startersFor` lists only what the profile can back.
import { globSync, readFileSync } from "node:fs";
import { join, sep } from "node:path";
import { describe, expect, it } from "vitest";
import { AREAS, areaById, areaLabel, DRAWN, startersFor } from "../../src/renderer/app/work/areas";
import { connector } from "./work-fixtures";

/** A skill as the engine lists it: `<origin>:<path>` id, its front matter name. */
const skill = (name: string, extra: { enabled?: boolean; problem?: string | null } = {}) => ({
  id: `bundled:${name}`,
  name,
  enabled: extra.enabled ?? true,
  problem: extra.problem ?? null,
});
const ALL_SKILLS = AREAS.flatMap((area) => area.starters.map((s) => skill(s.skill)));

describe("the areas table", () => {
  it("holds five areas, all drawn, in table order (R208)", () => {
    expect(AREAS.map((area) => area.id)).toEqual([
      "make",
      "sales",
      "marketing",
      "finance",
      "operations",
    ]);
    expect(DRAWN.map((area) => area.label)).toEqual([
      "Make",
      "Sales",
      "Marketing",
      "Finance",
      "Operations",
    ]);
  });

  it("gives every area and every starter a unique id", () => {
    const ids = AREAS.map((area) => area.id);
    expect(new Set(ids).size).toBe(ids.length);
    const starters = AREAS.flatMap((area) => area.starters.map((s) => s.id));
    expect(new Set(starters).size).toBe(starters.length);
  });

  it("writes every sentence plainly: no em dash, no emoji, no straight double quote", () => {
    for (const starter of AREAS.flatMap((area) => area.starters)) {
      expect(starter.say).not.toMatch(/[—"]/);
      expect(starter.say).not.toMatch(/\p{Extended_Pictographic}/u);
    }
  });

  it("ends every unfinished starter in a space, and no whole one", () => {
    for (const starter of AREAS.flatMap((area) => area.starters)) {
      if (starter.whole) expect(starter.say.endsWith(" ")).toBe(false);
      else expect(starter.say.endsWith(" ")).toBe(true);
    }
  });

  it("holds 50 starters at most, each of a kind its area lists, and no example sentence", () => {
    const all = AREAS.flatMap((area) => area.starters);
    expect(all.length).toBeLessThanOrEqual(50);
    expect(all).toHaveLength(50);
    for (const area of AREAS) {
      expect(area.ask).toBeNull();
      const kinds = area.kinds.map((k) => k.id);
      for (const starter of area.starters) expect(kinds).toContain(starter.kind);
    }
  });

  it("marks exactly the seven that act in another app, and fails a row without the flag (S-6)", () => {
    const all = AREAS.flatMap((area) => area.starters);
    for (const starter of all) expect(typeof Reflect.get(starter, "acts")).toBe("boolean");
    expect(all.filter((s) => s.acts).map((s) => s.title)).toEqual([
      "Quiet big deals chased",
      "One banner in every size",
      "A text before a webinar",
      "Overdue invoices chased",
      "Card charges cleaned up",
      "Receipts still missing",
      "Today's standup run",
    ]);
    // An acting starter is a whole sentence: it waits in the box for Return.
    for (const starter of all.filter((s) => s.acts)) expect(starter.whole).toBe(true);
  });

  it("names only connectors the engine's wire names (Provider or KeyProvider)", () => {
    const contract = readFileSync(
      join(__dirname, "..", "..", "src", "contract", "generated.ts"),
      "utf8",
    );
    const union = (name: string) => {
      const at = contract.indexOf(`export type ${name} =`);
      const end = contract.indexOf(";", at);
      return new Set([...contract.slice(at, end).matchAll(/"([a-z_]+)"/g)].map((m) => m[1]));
    };
    const offered = new Set([...union("Provider"), ...union("KeyProvider")]);
    const apps = AREAS.flatMap((area) => area.starters.flatMap((s) => s.app ?? []));
    expect(apps.length).toBeGreaterThan(0);
    for (const app of apps) expect(offered, app).toContain(app);
  });

  it("names an area by its id", () => {
    expect(areaById("finance")?.label).toBe("Finance");
    expect(areaById("people")).toBeNull();
    expect(areaLabel("make")).toBe("Make");
  });
});

describe("startersFor", () => {
  it("matches a starter to the engine's skill by name, never by its origin:path id", () => {
    const sales = areaById("sales");
    if (!sales) throw new Error("table");
    const listed = startersFor(sales.starters, [skill("sales-inbox")], []);
    expect(listed.map((s) => s.id)).toEqual(["sales-inbox"]);
    // A bare-id skill with another name is not this starter's.
    const other = startersFor(sales.starters, [{ ...skill("other"), id: "sales-inbox" }], []);
    expect(other).toEqual([]);
  });

  const sales = areaById("sales");
  const finance = areaById("finance");
  if (!sales || !finance) throw new Error("table");

  it("lists only starters whose skill is present, enabled and has no problem", () => {
    const skills = ALL_SKILLS.filter((s) => s.name !== "prospecting").map((s) =>
      s.name === "cold-outreach"
        ? { ...s, enabled: false }
        : s.name === "warm-outreach"
          ? { ...s, problem: "Missing file" }
          : s,
    );
    const ids = startersFor(sales.starters, skills, []).map((s) => s.id);
    // Starters on one app are left out too: no connector is offered here.
    expect(ids).toEqual([
      "account-tiering",
      "stakeholder-map",
      "sales-inbox",
      "pipeline-analysis",
      "competitor-battlecard",
      "pre-call-plan",
      "meeting-write-up",
    ]);
  });

  it("marks one that needs a category with nothing connected, naming an app the profile can connect", () => {
    const quickbooks = connector("quickbooks", "QuickBooks", "finance", "off");
    const matched = startersFor(finance.starters, ALL_SKILLS, [quickbooks]).find(
      (s) => s.id === "business-finance",
    );
    expect(matched).toMatchObject({
      id: "business-finance",
      canRun: false,
      needsName: "QuickBooks",
    });
  });

  it("names the category when no app of it can be connected", () => {
    const listed = startersFor(finance.starters, ALL_SKILLS, []);
    expect(listed.find((s) => s.id === "business-finance")).toMatchObject({
      canRun: false,
      needsName: "Finance",
    });
  });

  it("can run one whose category has a connected app", () => {
    const stripe = connector("stripe", "Stripe", "finance", "on");
    const listed = startersFor(finance.starters, ALL_SKILLS, [stripe]);
    expect(listed.find((s) => s.id === "business-finance")).toMatchObject({
      canRun: true,
      needsName: null,
    });
  });

  it("waits on its one app, and lists nothing for an app the profile does not offer", () => {
    expect(startersFor(finance.starters, ALL_SKILLS, []).map((s) => s.id)).not.toContain(
      "mercury-analyze-spend",
    );
    const off = connector("mercury", "Mercury", "finance", "off");
    expect(
      startersFor(finance.starters, ALL_SKILLS, [off]).find(
        (s) => s.id === "mercury-analyze-spend",
      ),
    ).toMatchObject({ canRun: false, needsName: "Mercury" });
    const on = connector("mercury", "Mercury", "finance", "on");
    expect(
      startersFor(finance.starters, ALL_SKILLS, [on]).find((s) => s.id === "mercury-analyze-spend"),
    ).toMatchObject({ canRun: true });
  });
});

describe("area names come from the table alone", () => {
  // Other lists with their own names: the connectors' business categories and the engine's
  // connector shelves, which are not areas.
  const ALLOWED = [
    "app/work/areas.ts",
    "app/connectors/connector-categories.ts",
    "api/engine-connectors.ts",
  ];
  const RENDERER = join(__dirname, "..", "..", "src", "renderer");
  const files = globSync("**/*.{ts,tsx}", { cwd: RENDERER })
    .map((file) => file.split(sep).join("/"))
    .filter((file) => !ALLOWED.includes(file) && !/\.test\.tsx?$/.test(file));

  it("types no area label anywhere else in the renderer", () => {
    const found = files.filter((file) =>
      /"(Sales|Marketing|Finance|Operations|Make)"/.test(
        readFileSync(join(RENDERER, file), "utf8"),
      ),
    );
    expect(found).toEqual([]);
  });
});

describe("a start's list key is its title (steward S-68, A-KEYS-7 ruling 1)", () => {
  // keep-place notes the start that was left by its list key, `starter:<title>`; two starts with one
  // title on one page would share a key. Starts come only from the table (`startersFor`): there is
  // no start the user makes, so no count suffix is needed while this holds.
  it.each(AREAS.filter((area) => area.starters.length > 0).map((area) => [area.id, area] as const))(
    "%s: no two starts in the table share a title",
    (_, area) => {
      const titles = area.starters.map((s) => s.title);
      expect(new Set(titles).size).toBe(titles.length);
    },
  );

  it.each(AREAS.filter((area) => area.starters.length > 0).map((area) => [area.id, area] as const))(
    "%s: no two starts listed on the page share a title, every app offered",
    (_, area) => {
      const apps = [...new Set(AREAS.flatMap((a) => a.starters.flatMap((s) => s.app ?? [])))].map(
        (id) => connector(id, id, "crm", "on"),
      );
      const titles = startersFor(area.starters, ALL_SKILLS, apps).map((s) => s.title);
      expect(titles.length).toBe(area.starters.length);
      expect(new Set(titles).size).toBe(titles.length);
    },
  );
});
