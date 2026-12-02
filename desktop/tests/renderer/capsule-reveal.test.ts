// An answer written out on the sheet (old Atlas pill-sheet.ts): a word at a time on capsule-pace's
// clock, markdown's marks riding with their words, every prefix keeping the answer's own lines; and
// the sheet as wide as its line, between its floor and 420px.
import { describe, expect, it } from "vitest";
import { revealedAt } from "../../src/renderer/app/capsule/reveal";
import { sheetWidthPx } from "../../src/renderer/app/capsule/sheet-width";
import { ANSWER_WORD_MS, revealMs } from "../../src/shared/capsule-pace";

describe("an answer written out", () => {
  const list = "Two times:\n\n- **10am** Thursday\n- 2pm";

  it("shows its first word at once and one more each beat", () => {
    expect(revealedAt(list, 0)).toBe("Two");
    expect(revealedAt(list, ANSWER_WORD_MS)).toBe("Two times:");
  });

  it("keeps the answer's own lines, a list's mark riding with the word after it", () => {
    expect(revealedAt(list, ANSWER_WORD_MS * 2)).toBe("Two times:\n\n- **10am**");
  });

  it("is whole by the time main's reading clock says it is", () => {
    expect(revealedAt(list, revealMs(list) - ANSWER_WORD_MS)).toBe(list);
  });

  it("shows an answer with no words whole", () => {
    expect(revealedAt("—", 0)).toBe("—");
  });
});

describe("the sheet's width", () => {
  it("is the line and its padding, held between the floor and 420px", () => {
    expect(sheetWidthPx(100, 140)).toBe(140);
    expect(sheetWidthPx(200, 140)).toBe(237);
    expect(sheetWidthPx(900, 336)).toBe(420);
    expect(sheetWidthPx(Number.NaN, 336)).toBe(336);
  });
});
