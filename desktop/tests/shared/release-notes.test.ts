// A version's notes are read at the edge: what the feed or the build carries is either notes the
// app can show, or nothing, never an error. The release check reads them by the same rules and
// says what is wrong.
import { describe, expect, it } from "vitest";
import {
  checkReleaseNotes,
  MOST_MORE_FIXES,
  MOST_NAME_LENGTH,
  MOST_SENTENCE_LENGTH,
  MOST_WORDS,
  readReleaseNotes,
} from "../../src/shared/release-notes";

const NOTES = {
  new: [{ name: "What's new", sentence: "Each new version of Atlas says what changed." }],
  fixed: ["A chat no longer turns bold again after a check-back."],
  more_fixes: 3,
};

describe("readReleaseNotes", () => {
  it("reads the notes the notes script writes, as an object or as the feed's text", () => {
    const read = {
      new: [{ name: "What's new", sentence: "Each new version of Atlas says what changed." }],
      fixed: ["A chat no longer turns bold again after a check-back."],
      moreFixes: 3,
    };
    expect(readReleaseNotes(NOTES)).toEqual(read);
    expect(readReleaseNotes(JSON.stringify(NOTES))).toEqual(read);
  });

  it("keeps at most five of each kind, and counts the lines past them as smaller fixes", () => {
    const many = {
      new: Array.from({ length: 7 }, (_, n) => ({ name: `New ${n}`, sentence: `Does ${n}.` })),
      fixed: Array.from({ length: 6 }, (_, n) => `Fixed ${n}.`),
      more_fixes: 4,
    };
    const read = readReleaseNotes(many);
    expect(read?.new.map(({ name }) => name)).toEqual([
      "New 0",
      "New 1",
      "New 2",
      "New 3",
      "New 4",
    ]);
    expect(read?.fixed).toHaveLength(5);
    expect(read?.moreFixes).toBe(4 + 2 + 1);
  });

  it("reads no further than the lines it keeps", () => {
    // A sixth line is counted, never read: one the app would refuse doesn't lose the five.
    const read = readReleaseNotes({
      new: [...Array.from({ length: 5 }, (_, n) => ({ name: `New ${n}`, sentence: "Does." })), 7],
      fixed: [],
      more_fixes: 0,
    });
    expect(read?.new).toHaveLength(5);
    expect(read?.moreFixes).toBe(1);
  });

  it("a sentence of exactly the most words is read", () => {
    const sentence = `${Array.from({ length: MOST_WORDS }, () => "word").join(" ")}.`;
    expect(readReleaseNotes({ ...NOTES, fixed: [sentence] })?.fixed).toEqual([sentence]);
  });

  it("only smaller fixes are still notes: Plus N smaller fixes", () => {
    expect(readReleaseNotes({ new: [], fixed: [], more_fixes: 2 })).toEqual({
      new: [],
      fixed: [],
      moreFixes: 2,
    });
  });

  it.each([
    ["nothing", undefined],
    ["null", null],
    ["markdown", "## What's new\n- Things"],
    ["an empty release", { new: [], fixed: [], more_fixes: 0 }],
    ["a highlight with no sentence", { ...NOTES, new: [{ name: "What's new" }] }],
    ["a blank name", { ...NOTES, new: [{ name: " ", sentence: "Does it." }] }],
    ["a fix that isn't words", { ...NOTES, fixed: [7] }],
    ["a count below zero", { ...NOTES, more_fixes: -1 }],
    ["a count that isn't whole", { ...NOTES, more_fixes: 1.5 }],
    ["electron-updater's list of notes", [{ version: "0.1.9", note: "Things" }]],
    [
      "a name past its length",
      { ...NOTES, new: [{ name: "n".repeat(MOST_NAME_LENGTH + 1), sentence: "Does it." }] },
    ],
    [
      "a New sentence past its length",
      { ...NOTES, new: [{ name: "Notes", sentence: "s".repeat(MOST_SENTENCE_LENGTH + 1) }] },
    ],
    ["a fix past its length", { ...NOTES, fixed: ["s".repeat(MOST_SENTENCE_LENGTH + 1)] }],
    ["a fix past its words", { ...NOTES, fixed: [`${"word ".repeat(MOST_WORDS)}more.`] }],
    [
      "a New sentence past its words",
      { ...NOTES, new: [{ name: "Notes", sentence: `${"a ".repeat(MOST_WORDS)}b.` }] },
    ],
    ["a count past its most", { ...NOTES, more_fixes: MOST_MORE_FIXES + 1 }],
  ])("%s is no notes", (_, value) => {
    expect(readReleaseNotes(value)).toBeNull();
  });
});

describe("checkReleaseNotes", () => {
  it("tells notes from an urgent fix's empty file", () => {
    expect(checkReleaseNotes(NOTES).kind).toBe("notes");
    expect(checkReleaseNotes({ new: [], fixed: [], more_fixes: 0 })).toEqual({ kind: "empty" });
  });

  it.each([
    ["markdown", "## What's new", /"new" and "fixed" lists/],
    ["a count past its most", { ...NOTES, more_fixes: 1e9 }, /more_fixes/],
    [
      "a long name",
      { ...NOTES, new: [{ name: "n".repeat(MOST_NAME_LENGTH + 1), sentence: "Does it." }] },
      /New line 1/,
    ],
    ["a blank fix", { ...NOTES, fixed: ["Works.", " "] }, /Fixed line 2/],
  ])("says what is wrong with %s", (_, value, problem) => {
    const checked = checkReleaseNotes(value);
    expect(checked.kind).toBe("wrong");
    expect(checked.kind === "wrong" && checked.problem).toMatch(problem);
  });
});
