// The first run says what the look is for (FIX-SPEC-PILL P19), and Screen Recording cannot be
// skipped on a Mac: the row is not optional, so the first run cannot finish with it off unless
// this computer cannot read it.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { DEFAULT_KEYS } from "../../src/shared/keys";

describe("the first run's Screen Recording row (P19)", () => {
  it("is not optional on a Mac, and says what the look is for in 24 words or fewer", async () => {
    Object.assign(globalThis, {
      window: { atlas: { platform: "darwin", keys: { now: () => DEFAULT_KEYS } } },
    });
    const { rowsFor } = await import("../../src/renderer/app/onboarding/grant-rows");
    const row = rowsFor(false).find((each) => each.key === "screen_recording");
    expect(row).toBeDefined();
    expect(row?.optional).toBeUndefined();
    expect(row?.body.split(/\s+/).length).toBeLessThanOrEqual(24);
    // The key is the user's own, through compose-key's helpers, never typed in.
    const source = readFileSync(
      join(__dirname, "../../src/renderer/app/onboarding/grant-rows.ts"),
      "utf8",
    );
    expect(source).not.toMatch(/⌥|\bOption\b|\bCtrl\b/);
  });
});
