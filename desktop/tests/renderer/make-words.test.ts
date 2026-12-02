// The first sentence of Atlas's last message on a make that ended with nothing (FIX-SPEC-R6 S12),
// as plain text: markdown's marks and a list's numbers out, a number in a sentence left in it.
import { expect, it } from "vitest";
import { firstSentence } from "../../src/renderer/app/make/make-words";

it.each([
  ["Here's the shape:\n\n**1. Why we're here.** The goal.", "Here's the shape: Why we're here."],
  [
    "The plan, straight through: **1. Why** the goal. Then more.",
    "The plan, straight through: Why the goal.",
  ],
  ["- **Slide one** first. Then two.", "Slide one first."],
  ["I can't build a deck over 20. Want a shorter one?", "I can't build a deck over 20."],
  ["Do you want 3 or 4? Tell me and I'll build it.", "Do you want 3 or 4?"],
])("%j reads %j", (said, sentence) => {
  expect(firstSentence(said)).toBe(sentence);
});
