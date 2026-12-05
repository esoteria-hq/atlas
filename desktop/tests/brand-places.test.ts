// The mark and the orb, one rule.
import { readFileSync, readdirSync } from "node:fs";
import { join, relative, resolve, sep } from "node:path";
import { expect, it } from "vitest";

const renderer = resolve(__dirname, "../src/renderer");

const PLACES: Record<string, { Orb?: string[]; Knot?: string[]; Lockup?: string[] }> = {
  "app/shell/Rail.tsx": { Knot: ["20"], Lockup: ["RAIL_LOCKUP"] },
  "components/takeover.tsx": { Lockup: ["APP_LOCKUP"] },
  "app/home/HomeScreen.tsx": { Orb: ["72", "tight ? 36 : 48"] },
  "app/session/new-chat-invite.tsx": { Orb: ["short ? 36 : 72"] },
  "app/access/PlanScreen.tsx": { Orb: ["72", "104"] },
  "app/access/SignedOut.tsx": { Orb: ["128", "18"] },
  "app/onboarding/Onboarding.tsx": { Orb: ["18"] },
  "app/first-launch/SettingUpHere.tsx": { Orb: ["72"] },
  "app/first-launch/EngineUpdating.tsx": { Orb: ["72"] },
  "app/first-launch/SetUpChecklist.tsx": { Orb: ["18"] },
  "app/first-launch/PlanSetUp.tsx": { Orb: ["18"] },
  "app/session/StatusLine.tsx": { Orb: ["18"] },
  "app/session/StepLine.tsx": { Orb: ["18"] },
  "app/needs/NeedsLine.tsx": { Orb: ["24"] },
  "app/make/MakePage.tsx": { Orb: ["24"] },
  "app/work/board/RunningTile.tsx": { Orb: ["24"] },
  "app/make/sites/SiteTile.tsx": { Orb: ["18"] },
  "app/make/sites/SiteView.tsx": { Orb: ["24"] },
  "components/page.tsx": { Orb: ["24"] },
  "app/page-ask/PageAnswers.tsx": { Orb: ["30"] },
  "app/routines/RoutineCards.tsx": { Orb: ["30"] },
  "components/ask-frame.tsx": { Orb: ["30"] },
};

const ORB_SIZES = new Set([18, 22, 24, 30, 36, 48, 72, 104, 128]);

function* files(dir: string): Generator<string> {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) yield* files(path);
    else if (/\.tsx$/.test(entry.name) && !/ \d\.tsx$/.test(entry.name)) yield path;
  }
}

function uses(): Record<string, Record<string, string[]>> {
  const found: Record<string, Record<string, string[]>> = {};
  for (const path of files(renderer)) {
    const file = relative(renderer, path).split(sep).join("/");
    for (const m of readFileSync(path, "utf8").matchAll(/<(Orb|Knot|Lockup)\b([^>]*)>/g)) {
      const [, what, props] = m as unknown as [string, "Orb" | "Knot" | "Lockup", string];
      const size = /size=\{([^}]*)\}/.exec(props)?.[1] ?? "(default)";
      ((found[file] ??= {})[what] ??= []).push(size);
    }
  }
  return found;
}

it("draws the mark and the orb only at the places and sizes V-R10 lists", () => {
  const found = uses();
  const sorted = (table: Record<string, Record<string, string[]>>) =>
    Object.fromEntries(
      Object.entries(table)
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([file, kinds]) => [
          file,
          Object.fromEntries(
            Object.entries(kinds)
              .sort(([a], [b]) => a.localeCompare(b))
              .map(([kind, sizes]) => [kind, [...new Set(sizes)].sort()]),
          ),
        ]),
    );
  expect(sorted(found)).toEqual(sorted(PLACES as Record<string, Record<string, string[]>>));
});

it("sizes every orb from the allowed set", () => {
  for (const [file, kinds] of Object.entries(PLACES))
    for (const size of kinds.Orb ?? [])
      for (const n of size.match(/\d+/g) ?? [])
        expect(ORB_SIZES.has(Number(n)), `${file}: ${n}`).toBe(true);
});

it("draws one lockup size in the app: 40 px tall", () => {
  const brand = readFileSync(join(renderer, "components/brand.tsx"), "utf8");
  const size = Number(/export const APP_LOCKUP = (\d+);/.exec(brand)?.[1]);
  expect(Math.round(size * 1.9)).toBe(40);
});

it("draws the lit small cut at 40 px tall and over, the flat cut under (S-39)", () => {
  const brand = readFileSync(join(renderer, "components/brand.tsx"), "utf8");
  expect(/export const LIT_FROM_PX = (\d+);/.exec(brand)?.[1]).toBe("40");
  expect(brand).toMatch(/^const LIT = \{ lockup: lockupSmallLit, mark: markSmallLit \};$/m);
  const size = Number(/export const APP_LOCKUP = (\d+);/.exec(brand)?.[1]);
  for (const [file, kinds] of Object.entries(PLACES)) {
    for (const lockup of kinds.Lockup ?? [])
      expect(["APP_LOCKUP", "RAIL_LOCKUP"], `${file}: ${lockup}`).toContain(lockup);
    for (const mark of kinds.Knot ?? []) expect(Number(mark), file).toBeLessThan(40);
  }
  expect(Math.round(size * 1.9)).toBeGreaterThanOrEqual(40);
});
