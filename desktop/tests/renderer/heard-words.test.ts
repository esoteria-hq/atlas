// The sentence a spoken word gets when its card changed under it is one sentence in the window and
// the capsule (REVIEW-1-3, doubt 6). heard.ts is the queue's file and keeps its own copy until it
// imports shared/heard-words.ts; until then this fails the suite if the two ever differ.
import { describe, expect, it } from "vitest";
import { CARD_CHANGED as WINDOW } from "../../src/renderer/app/shell/heard";
import { CARD_CHANGED as SHARED } from "../../src/shared/heard-words";

describe("The card changed. Say it again.", () => {
  it("is the same words in the window and the capsule", () => {
    expect(WINDOW).toBe(SHARED);
  });
});
