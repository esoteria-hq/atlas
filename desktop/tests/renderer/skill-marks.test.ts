// What a skill wears wherever it is listed: Work's own mark for a start, a chosen one for the rest
// Atlas brings, the app's logo for one that works in an app.
import { readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { iconOf, logoOf } from "../../src/renderer/app/connectors/connector-logos";
import { skillApp, skillIcon } from "../../src/renderer/app/teammates/skill-icon";
import { skillTitle } from "../../src/renderer/app/teammates/skill-title";
import { apart, skillWork } from "../../src/renderer/app/teammates/skill-work";
import { AREAS } from "../../src/renderer/app/work/areas";
import { engineSkill } from "./fake-skills";

const SHIPPED = readdirSync(join(import.meta.dirname, "../../../skills"));

describe("a skill's mark", () => {
  it("is the one Work's start on it wears, never the user's own flag", () => {
    for (const { skill, mark } of AREAS.flatMap((area) => area.starters)) {
      if (!mark) continue;
      expect([skill, skillIcon({ name: skill })]).toEqual([skill, mark === "flag" ? "plan" : mark]);
    }
  });

  it("is a person's for who decides, tiers for tiers, a plan for a plan, figures for what worked", () => {
    expect(skillIcon({ name: "stakeholder-map" })).toBe("people");
    expect(skillIcon({ name: "account-tiering" })).toBe("tiers");
    expect(skillIcon({ name: "marketing-plan" })).toBe("plan");
    expect(skillIcon({ name: "social-content-performance" })).toBe("dashboard");
  });

  it("is the app's logo when it works in one app, and that logo is held", () => {
    expect(skillApp(engineSkill("using-hubspot"))).toBe("hubspot");
    expect(skillApp(engineSkill("canva-resize-for-social-media"))).toBe("canva");
    expect(skillApp(engineSkill("prospecting"))).toBeNull();
    expect(skillApp(engineSkill("notion-notes", { origin: "personal" }))).toBeNull();
    for (const { skill } of AREAS.flatMap((area) => area.starters)) {
      const app = skillApp(engineSkill(skill));
      if (app) expect([app, !!(logoOf(app) ?? iconOf(app))]).toEqual([app, true]);
    }
  });

  it("has a name to match in the skills Atlas ships", () => {
    for (const name of ["prospecting", "stakeholder-map", "morning-brief", "crm-work"])
      expect(SHIPPED).toContain(name);
  });
});

it("writes a skill's name as people do", () => {
  expect(skillTitle("crm-work")).toBe("CRM work");
  expect(skillTitle("meeting-write-up")).toBe("Meeting write-up");
  expect(skillTitle("using-hubspot")).toBe("Using HubSpot");
});

it("files a skill under the work it does: Work's own area for a start, a kind for the rest", () => {
  expect(skillWork(engineSkill("cash-forecast"), false)).toBe("Finance");
  expect(skillWork(engineSkill("crm-work", { category: "Business & Research" }), false)).toBe(
    "Sales",
  );
  expect(skillWork(engineSkill("pdf", { category: "Documents & Briefs" }), false)).toBe(
    "Documents",
  );
  expect(skillWork(engineSkill("crm-work"), true)).toBe("Your skills");
});

it("sets things of one mark apart while it can, and loses none", () => {
  const set = apart(["a1", "a2", "b1", "b2", "c1", "d1"], (one) => one.charAt(0));
  expect([...set].sort()).toEqual(["a1", "a2", "b1", "b2", "c1", "d1"]);
  for (const [at, one] of set.entries()) expect(set[at + 1]?.charAt(0)).not.toBe(one.charAt(0));
});
