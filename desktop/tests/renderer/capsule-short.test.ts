// The capsule's done beat says what ran in four words or fewer (FIX-SPEC-PILL P4): every `acted(`
// in heard.ts passes a short that is a literal of four words or fewer or capsuleShort's, and
// capsuleShort keeps every doing a page offers to four.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { capsuleShort } from "../../src/renderer/app/shell/heard";

const SOURCE = readFileSync(join(__dirname, "../../src/renderer/app/shell/heard.ts"), "utf8");
/** Words as the capsule's budget counts them: a money figure is one word. */
const words = (text: string) =>
  (text.match(/[$€£₹]?[\p{L}\p{N}][\p{L}\p{N}.,:'’%-]*/gu) ?? []).length;

describe("the done beat's words", () => {
  it("every acted( in heard.ts passes a short of four words or fewer", () => {
    const calls = [...SOURCE.matchAll(/\bacted\(([\s\S]*?)\);?\n/g)].map((m) => m[1] ?? "");
    const shorts = calls
      .filter((args) => !args.startsWith("notice: string"))
      .map((args) => args.slice(args.lastIndexOf(",") + 1).trim());
    expect(shorts.length).toBeGreaterThanOrEqual(4);
    for (const short of shorts) {
      if (short.startsWith("capsuleShort(")) continue;
      const literal = short.match(/^"([^"]*)"$/)?.[1];
      expect(literal, short).toBeDefined();
      expect(words(literal ?? ""), short).toBeLessThanOrEqual(4);
    }
    // `going(x)` is acted(goes(x), capsuleShort(x)).
    expect(SOURCE).toContain("acted(goes(doing), capsuleShort(doing))");
  });

  it("keeps every doing a page offers to four words", () => {
    const doings = [
      "Sending it",
      "Setting it aside",
      "Dismissing it",
      "Setting it to $30,000",
      "Opening Sales",
      "Opening What Atlas did",
      ...LONG_DOINGS.map(([, said]) => said),
    ];
    for (const doing of doings) {
      const short = capsuleShort(doing);
      expect(words(short), short).toBeLessThanOrEqual(4);
      expect(short.endsWith("."), short).toBe(true);
    }
    expect(capsuleShort("Setting it aside")).toBe("Setting it aside.");
  });

  it("says each long doing a page offers in words that read right", () => {
    const pinned = new Map(LONG_DOINGS.map(([doing, , short]) => [doing, short]));
    const offered = renderedDoings();
    for (const doing of offered) {
      if (doing.split(/\s+/).length <= 4 && !doing.includes("…")) continue;
      expect(pinned.has(doing), `"${doing}" is over four words: pin its short in LONG_DOINGS`).toBe(
        true,
      );
    }
    for (const [doing, said, short] of LONG_DOINGS) {
      expect(offered, `"${doing}" is no longer offered`).toContain(doing);
      expect(capsuleShort(said), said).toBe(short);
    }
  });
});

/** Every doing over four words a page offers, as its source writes it (`…` for a name filled in),
 * an example of it said, and the capsule's short for that example. */
const LONG_DOINGS: readonly (readonly [string, string, string])[] = [
  ["Going back to your Rolodex", "Going back to your Rolodex", "Going back."],
  ["Telling Atlas “…”", "Telling Atlas “Stop this execution”", "Telling Atlas."],
  [
    "Drafting the offer. It waits in Needs you",
    "Drafting the offer. It waits in Needs you",
    "Drafting it.",
  ],
  ["Asking “…”", "Asking “What should I push for before Friday?”", "Asking it."],
  ["Choosing “…”", "Choosing “Tuesday at 2 or 3”", "Choosing it."],
  ["Opening …", "Opening Google Calendar for Work", "Opening it."],
  ["Opening … in Connectors", "Opening Google Calendar in Connectors", "Opening it."],
  ["Running …", "Running Weekly pipeline review now", "Running it."],
  ["Turning … …", "Turning off Weekly pipeline review", "Turning it off."],
  ["Turning … the …", "Turning on the morning brief", "Turning it on."],
];

/** The doings the renderer's pages offer (`doing: "…"`, `doing={`…`}`), a name filled in as `…`. */
function renderedDoings(): string[] {
  const root = join(__dirname, "../../src/renderer");
  const files = readdirSync(root, { recursive: true, encoding: "utf8" }).filter((path) =>
    /\.tsx?$/.test(path),
  );
  const doings = files.flatMap((path) =>
    [
      ...readFileSync(join(root, path), "utf8").matchAll(
        /\bdoing(?:: |=\{?)(?:"([^"]*)"|`([^`]*)`)/g,
      ),
    ].map((m) => (m[1] ?? m[2] ?? "").replace(/\$\{[^}]*\}/g, "…")),
  );
  return [...new Set(doings)];
}
