// The release notes check: a bumped version has notes the app can show.
import { describe, expect, it } from "vitest";
import { notesProblem } from "../scripts/check-release-notes";

const NOTES = JSON.stringify({
  new: [{ name: "What's new", sentence: "Each new version of Atlas says what changed." }],
  fixed: [],
  more_fixes: 2,
});
const EMPTY = JSON.stringify({ new: [], fixed: [], more_fixes: 0 });

describe("notesProblem", () => {
  it("passes notes the app can show, and an urgent fix's empty file", () => {
    expect(notesProblem({ version: "0.1.9", text: NOTES, required: true })).toBeNull();
    expect(notesProblem({ version: "0.1.9", text: EMPTY, required: true })).toBeNull();
  });

  it("a version that wasn't bumped needs no notes", () => {
    expect(notesProblem({ version: "0.1.8", text: null, required: false })).toBeNull();
  });

  it.each([
    ["text that isn't JSON", "## What's new", /isn't JSON/],
    ["markdown in JSON", JSON.stringify("## What's new"), /"new" and "fixed" lists/],
    [
      "a sentence too long for the card",
      JSON.stringify({ new: [], fixed: ["word ".repeat(40)], more_fixes: 0 }),
      /Fixed line 1/,
    ],
  ])("refuses %s, even unbumped, by the app's own rules", (_, text, problem) => {
    expect(notesProblem({ version: "0.1.9", text, required: false })).toMatch(problem);
  });
});
