// Ruling 1 (FIX-SPEC-R6): a starter's words ship only if a test proves them. Every `say` is word
// for word, in order, in a request of evals/skill_picking/cases.json whose expected skills include
// the starter's skill. A starter this cannot find is cut from the table, never reworded.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { KINDS, SITE_ID, TOOL_SKILL } from "../../src/renderer/app/make/kinds";
import { AREAS } from "../../src/renderer/app/work/areas";

const REPO = join(__dirname, "..", "..", "..");
const { cases } = JSON.parse(
  readFileSync(join(REPO, "evals", "skill_picking", "cases.json"), "utf8"),
) as { cases: { id: string; request: string; expected: string[] }[] };

/** The words a case must hold: the starter's, less an unfinished one's trailing space, and less
 * the one full stop the desktop adds to a whole sentence the eval's request goes on after. */
function provenBy(say: string, request: string): boolean {
  const words = say.trimEnd();
  if (request.includes(words)) return true;
  return words.endsWith(".") && request.includes(words.slice(0, -1));
}

describe("every starter is proven by the skill-picking eval", () => {
  const starters = AREAS.flatMap((area) => area.starters.map((s) => [area.id, s] as const));

  it("reads the eval's cases", () => {
    expect(cases.length).toBeGreaterThan(0);
  });

  it.each(starters)("%s: %o", (_, starter) => {
    const proof = cases.filter(
      (c) => c.expected.includes(starter.skill) && provenBy(starter.say, c.request),
    );
    expect(
      proof.map((c) => c.id),
      `no case pins "${starter.say}" to ${starter.skill}`,
    ).not.toEqual([]);
  });
});

describe("Make's Tool kind is proven too (FIX-SPEC-CODING-1 C1-R1)", () => {
  it("starts word for word a case whose expected skills include app-creation", () => {
    const tool = KINDS.find((kind) => kind.id === SITE_ID);
    if (!tool) throw new Error("no Tool kind");
    expect(TOOL_SKILL).toBe("app-creation");
    const proof = cases.filter(
      (c) => c.expected.includes(TOOL_SKILL) && c.request.startsWith(tool.startsWith.trimEnd()),
    );
    expect(proof.map((c) => c.id)).not.toEqual([]);
  });
});
