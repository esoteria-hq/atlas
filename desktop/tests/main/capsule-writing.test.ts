import { describe, expect, it } from "vitest";
import { isWritingAction } from "../../src/preload/capsule";

describe("a writing decision", () => {
  it("carries only the take and a known choice, never new text or a destination", () => {
    const choice = { kind: "writing", id: "take-3", act: "accept" };
    for (const act of ["accept", "original", "undo", "copy", "close"])
      expect(isWritingAction({ ...choice, act })).toBe(true);

    for (const invalid of [
      null,
      { ...choice, kind: "insert" },
      { ...choice, id: " " },
      { ...choice, id: 1 },
      { ...choice, act: "send" },
      { ...choice, text: "something else" },
      { ...choice, app: "Mail" },
    ])
      expect(isWritingAction(invalid)).toBe(false);
  });
});
