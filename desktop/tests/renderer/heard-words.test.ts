// The sentence a spoken word gets when its card changed under it is one sentence in the window and
// the capsule.
import { describe, expect, it } from "vitest";
import { CARD_CHANGED as WINDOW } from "../../src/renderer/app/shell/heard";
import { CARD_CHANGED as SHARED } from "../../src/shared/heard-words";

describe("The card changed. Say it again.", () => {
  it("is the same words in the window and the capsule", () => {
    expect(WINDOW).toBe(SHARED);
  });
});
