// Where a start's words may stop, in the table the engine serves and evals prove.
import { describe, expect, it } from "vitest";
import { AREAS, type Starter } from "../../src/renderer/app/work/areas";

const ROWS: readonly Starter[] = AREAS.flatMap((area) => area.starters);

describe("the table's breaks", () => {
  it.each(ROWS.filter((one) => one.ends?.length).map((one) => [one.title, one] as const))(
    "%s: every break is the row's own words from the first, stopped before a space or a comma",
    (_, one) => {
      expect(one.whole).toBe(true);
      for (const end of one.ends ?? []) {
        expect(one.say.startsWith(end)).toBe(true);
        expect([" ", ","]).toContain(one.say.charAt(end.length));
      }
    },
  );
});
