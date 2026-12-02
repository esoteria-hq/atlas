// Atlas's own small visual on an answer (FIX-SPEC-PILL P23 as reconciled: the catalog's showing
// lane, kept in shared code, drawn from typed data and never trusted as it arrives). Bounds are
// enforced before the view is sent: out of bounds, the visual is dropped whole and the words stand.
import { describe, expect, it } from "vitest";
import { answerVisualOf, chartScale } from "../../src/shared/answer-visual";

describe("the answer's visual, bounded (P23)", () => {
  it("keeps a figure, cutting its label at 40 and its value at 16", () => {
    expect(
      answerVisualOf({ kind: "figure", label: "L".repeat(50), value: "V".repeat(20) }),
    ).toEqual({ kind: "figure", label: "L".repeat(40), value: "V".repeat(16) });
  });

  it("keeps a table of 1 to 4 columns and 1 to 6 rows, cells cut at 24", () => {
    const table = answerVisualOf({
      kind: "table",
      columns: ["Deal", "Value"],
      rows: [["Acme pilot that runs very long indeed", "$48,000"]],
    });
    expect(table).toEqual({
      kind: "table",
      columns: ["Deal", "Value"],
      rows: [["Acme pilot that runs ver", "$48,000"]],
    });
    expect(
      answerVisualOf({ kind: "table", columns: ["a", "b", "c", "d", "e"], rows: [["1"]] }),
    ).toBeNull();
    expect(
      answerVisualOf({
        kind: "table",
        columns: ["a"],
        rows: Array.from({ length: 7 }, () => ["1"]),
      }),
    ).toBeNull();
  });

  it("keeps a chart of 2 to 24 finite points, and drops one with a non-finite value", () => {
    const points = (values: number[]) => values.map((value, i) => ({ label: `W${i}`, value }));
    expect(
      answerVisualOf({ kind: "chart", form: "line", label: "Signups", points: points([1, 2]) }),
    ).toMatchObject({ kind: "chart", form: "line" });
    expect(
      answerVisualOf({ kind: "chart", form: "line", label: "Signups", points: points([1]) }),
    ).toBeNull();
    expect(
      answerVisualOf({
        kind: "chart",
        form: "bars",
        label: "Signups",
        points: points([1, Number.NaN]),
      }),
    ).toBeNull();
    expect(answerVisualOf({ kind: "map" })).toBeNull();
    expect(answerVisualOf(undefined)).toBeNull();
  });

  it("draws the value axis from zero, so a small change is never a cliff", () => {
    const y = chartScale([98, 99, 100], 96);
    // The lowest point is drawn more than 90% of the way up from the baseline.
    expect(y(98)).toBeLessThan(96 * 0.1);
  });
});
