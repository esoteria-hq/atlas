// V-R10 (audit/FIX-SPEC-VISUAL.md): the mark and the orb, one rule. The mark (the lockup, or the
// Gather mark alone) is the identity in a header; the orb is Atlas itself, beside its own words or
// telling its state. This pins the table: every use of `Orb`, `Knot` and `Lockup` in the renderer
// is a place listed here, at a size listed here. A new use, or a new size, fails until V-R10's
// table and this list say it.
import { readFileSync, readdirSync } from "node:fs";
import { join, relative, resolve, sep } from "node:path";
import { expect, it } from "vitest";

const renderer = resolve(__dirname, "../src/renderer");

/** Each place: the file, what it draws and at which sizes (the size expression as written). */
const PLACES: Record<string, { Orb?: string[]; Knot?: string[]; Lockup?: string[] }> = {
  // The mark: the lockup at 40 px tall in the open rail and every takeover header; the mark alone
  // at 20 px in the folded rail.
  "app/shell/Rail.tsx": { Knot: ["20"], Lockup: ["RAIL_LOCKUP"] },
  "components/takeover.tsx": { Lockup: ["APP_LOCKUP"] },
  // The orb.
  "app/home/HomeScreen.tsx": { Orb: ["72", "tight ? 36 : 48"] },
  // An empty new chat's invitation: Atlas above its "What should we work on?", as Home's first run
  // draws it, small beside it on a short window (the user's ruling, 2026-11-17, option D).
  "app/session/new-chat-invite.tsx": { Orb: ["short ? 36 : 72"] },
  "app/access/PlanScreen.tsx": { Orb: ["72", "104"] },
  "app/access/SignedOut.tsx": { Orb: ["128", "18"] },
  "app/onboarding/Onboarding.tsx": { Orb: ["18"] },
  // A first launch setting Atlas up on this Mac (ESO-613, the approved screens of 2026-11-30):
  // Atlas working over its checklist, and beside the step it is on; the same over updating Atlas
  // on this Mac after the app updated (ESO-853, approved on PR #739, 2026-12-01).
  "app/first-launch/SettingUpHere.tsx": { Orb: ["72"] },
  "app/first-launch/EngineUpdating.tsx": { Orb: ["72"] },
  "app/first-launch/SetUpChecklist.tsx": { Orb: ["18"] },
  "app/first-launch/PlanSetUp.tsx": { Orb: ["18"] },
  "app/session/StatusLine.tsx": { Orb: ["18"] },
  "app/session/StepLine.tsx": { Orb: ["18"] },
  "app/needs/NeedsLine.tsx": { Orb: ["24"] },
  "app/make/MakePage.tsx": { Orb: ["24"] },
  "app/work/board/RunningTile.tsx": { Orb: ["24"] },
  // FIX-SPEC-CODING-1 C1-R8: a change Atlas is working on, its site tile's foot and its row.
  "app/make/sites/SiteTile.tsx": { Orb: ["18"] },
  "app/make/sites/SiteView.tsx": { Orb: ["24"] },
  "components/page.tsx": { Orb: ["24"] },
  "app/page-ask/PageAnswers.tsx": { Orb: ["30"] },
  "app/routines/RoutineCards.tsx": { Orb: ["30"] },
  "components/ask-frame.tsx": { Orb: ["30"] },
};

/** The only sizes allowed without a new ruling (V-R10). */
const ORB_SIZES = new Set([18, 22, 24, 30, 36, 48, 72, 104, 128]);

function* files(dir: string): Generator<string> {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) yield* files(path);
    else if (/\.tsx$/.test(entry.name) && !/ \d\.tsx$/.test(entry.name)) yield path;
  }
}

/** Every `<Orb size={...}>`, `<Knot size={...}>` and `<Lockup size={...}>` in the renderer. */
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
  // Read from the source: this suite runs in node, without the renderer's JSX.
  const brand = readFileSync(join(renderer, "components/brand.tsx"), "utf8");
  const size = Number(/export const APP_LOCKUP = (\d+);/.exec(brand)?.[1]);
  expect(Math.round(size * 1.9)).toBe(40);
});

it("draws the lit small cut at 40 px tall and over, the flat cut under (S-39)", () => {
  const brand = readFileSync(join(renderer, "components/brand.tsx"), "utf8");
  expect(/export const LIT_FROM_PX = (\d+);/.exec(brand)?.[1]).toBe("40");
  // One line names the lit files; naming the flat ones there undoes it.
  expect(brand).toMatch(/^const LIT = \{ lockup: lockupSmallLit, mark: markSmallLit \};$/m);
  // Which file each place draws: the lockup (open rail, takeover headers) at 40 px is lit; the
  // mark alone (folded rail) at 20 px is flat.
  const size = Number(/export const APP_LOCKUP = (\d+);/.exec(brand)?.[1]);
  for (const [file, kinds] of Object.entries(PLACES)) {
    for (const lockup of kinds.Lockup ?? [])
      expect(["APP_LOCKUP", "RAIL_LOCKUP"], `${file}: ${lockup}`).toContain(lockup);
    for (const mark of kinds.Knot ?? []) expect(Number(mark), file).toBeLessThan(40);
  }
  expect(Math.round(size * 1.9)).toBeGreaterThanOrEqual(40);
});
