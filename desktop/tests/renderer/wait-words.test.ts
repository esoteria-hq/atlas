// A waiting task in the rep's words: Atlas's own waits read as working, every wait the rep can act
// on has words, and no wait code ever reaches the screen.
import { describe, expect, it } from "vitest";
import { WAIT_MEANINGS } from "../../src/contract/generated";
import { waitWords } from "../../src/renderer/lib/wait-words";

describe("waitWords", () => {
  it("reads Atlas's own waits as working", () => {
    for (const wait of ["children", "command", "capacity", "provider", "routine-retry"]) {
      expect(waitWords(wait)).toBe("Working");
    }
  });

  it("gives every wait the rep can act on its own words, never the code", () => {
    const waits = [
      "answer",
      "approval",
      "sign-in",
      "budget",
      "quota",
      "check-in",
      "reconciliation",
      "stalled",
      "checkpoint",
      "context",
      "iterations",
      "provider-exhausted",
      "blocked",
    ];
    for (const wait of waits) {
      const words = waitWords(wait);
      expect(words).not.toBe("Waiting");
      expect(words).not.toContain(wait);
    }
  });

  it("says work held at the user's plan's usage limit waits for the plan, not that it failed", () => {
    expect(waitWords("plan-limit")).toBe("Waiting for your plan's usage limit to reset");
  });

  it("says every wait the engine's table names in words, never its code", () => {
    for (const wait of Object.keys(WAIT_MEANINGS))
      expect(waitWords(wait)).not.toMatch(new RegExp(`\\b${wait}\\b`));
  });

  it("says only Waiting for a wait it has no words for", () => {
    expect(waitWords("something-new")).toBe("Waiting");
    expect(waitWords(null)).toBe("Waiting");
  });
});
