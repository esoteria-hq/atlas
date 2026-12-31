// Which short stretches stand under what needs the user, so the area's board comes right after.
import { describe, expect, it } from "vitest";
import { fitsBeside } from "../../src/renderer/app/work/beside";

const none = { needs: 0, underWay: 0, today: 0, noticed: 0 };

describe("the lane's first column", () => {
  it("holds what fits under Needs you in a window of 900", () => {
    expect(fitsBeside(680, { ...none, needs: 3, noticed: 2 })).toContain("noticed");
  });

  it("sends what doesn't fit behind the board in a short window", () => {
    expect(fitsBeside(400, { ...none, needs: 3, noticed: 2 })).not.toContain("noticed");
    expect(fitsBeside(400, { ...none, needs: 1, today: 1, noticed: 2 })).toEqual([
      "underWay",
      "today",
    ]);
  });
});
