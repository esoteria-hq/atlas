// The line a start key shows at rest (DESIGN-ROUND-START-TILES 7.1, rulings 2 and 3): a start the
// user finishes draws the gap; a whole start shows the longest of its every word, its first
// sentence, a chosen break or its most whole words that fits, and nothing ever ends in typed dots.
import { describe, expect, it } from "vitest";
import { AREAS, type Starter } from "../../src/renderer/app/work/areas";
import { lineCandidates, lineText, startLine } from "../../src/renderer/app/work/start-line";

const ROWS: readonly Starter[] = AREAS.flatMap((area) => area.starters);
const row = (title: string) => {
  const one = ROWS.find((each) => each.title === title);
  if (!one) throw new Error(title);
  return one;
};
const all = () => true;
const LETTER = /[\p{L}\p{N}']/u;

describe("the table's breaks", () => {
  it("are fifty rows, sixteen with breaks", () => {
    expect(ROWS).toHaveLength(50);
    expect(ROWS.filter((one) => one.ends?.length)).toHaveLength(16);
  });

  it.each(ROWS.filter((one) => one.ends?.length).map((one) => [one.title, one] as const))(
    "%s: every break is the row's own words from the first, stopped before a space or a comma",
    (_, one) => {
      expect(one.whole).toBe(true);
      for (const end of one.ends ?? []) {
        expect(one.say.startsWith(end)).toBe(true);
        expect([" ", ","]).toContain(one.say.charAt(end.length));
      }
    },
  );

  it("are given longest first", () => {
    for (const one of ROWS) {
      const lengths = (one.ends ?? []).map((end) => end.length);
      expect(lengths).toEqual([...lengths].sort((a, b) => b - a));
    }
  });
});

describe("startLine", () => {
  it("draws the blank for a start the user finishes, and never an ellipsis", () => {
    for (const one of ROWS.filter((each) => !each.whole)) {
      const line = startLine(one, all);
      expect(line.form).toBe("blank");
      expect(line.words).toBe(one.say.trimEnd());
      expect(lineText(line)).not.toMatch(/…|\.\.\./);
      expect(lineCandidates(one)).toHaveLength(1);
    }
  });

  it("never draws a blank for a whole start", () => {
    for (const one of ROWS.filter((each) => each.whole))
      for (const line of lineCandidates(one)) expect(line.form).not.toBe("blank");
  });

  it("shows every word when every candidate fits (no layout to ask)", () => {
    for (const one of ROWS.filter((each) => each.whole)) {
      const line = startLine(one, all);
      expect(line.form).toBe("whole");
      expect(lineText(line)).toBe(`“${one.say}”`);
    }
  });

  it("tries every word, then the first sentence, then the breaks, then whole words", () => {
    const quarter = row("Will you hit the quarter");
    expect(lineCandidates(quarter).slice(0, 2)).toEqual([
      { form: "whole", words: quarter.say },
      { form: "sentence", words: "Are we going to hit the quarter?" },
    ]);
    const deals = row("Quiet big deals chased");
    expect(lineCandidates(deals).map((line) => line.form)).toEqual(["whole", "break", "break"]);
    // Whole words (rule 4) only for a start with no chosen breaks.
    const served = { say: "Look at the pipeline and tell me how much of it slips.", whole: true };
    const forms = lineCandidates(served).map((line) => line.form);
    expect(forms[0]).toBe("whole");
    expect(forms.slice(1).every((form) => form === "word")).toBe(true);
  });

  it("gives its candidates longest first, for every row", () => {
    for (const one of ROWS) {
      const lengths = lineCandidates(one).map((line) => line.words.length);
      expect(lengths).toEqual([...lengths].sort((a, b) => b - a));
    }
  });

  it("takes the first candidate that fits", () => {
    const deals = row("Quiet big deals chased");
    const line = startLine(deals, (one) => one.words.length <= 40);
    expect(line).toEqual({ form: "break", words: "In HubSpot, find every deal over $50k" });
    expect(lineText(line)).toBe("“In HubSpot, find every deal over $50k\u00a0…”");
  });

  it("rule 4 steps back past a last word of three letters or fewer and drops a trailing comma", () => {
    const served = {
      say: "Look at the pipeline, and tell me how much of it is at risk.",
      whole: true,
    };
    const words = lineCandidates(served).filter((line) => line.form === "word");
    expect(words.length).toBeGreaterThan(0);
    for (const line of words) {
      const last = line.words.split(" ").at(-1) ?? "";
      expect(last.replace(/[^\p{L}\p{N}']/gu, "").length).toBeGreaterThan(3);
      expect(line.words).not.toMatch(/,$/);
      expect(line.words.split(" ").length).toBeGreaterThanOrEqual(3);
      expect(served.say.startsWith(line.words)).toBe(true);
    }
    expect(words.map((line) => line.words)).toContain("Look at the pipeline");
  });

  it("draws no line when fewer than three words fit", () => {
    expect(startLine({ say: "Tell me everything you know.", whole: true }, () => false)).toEqual({
      form: "none",
      words: "",
    });
  });

  it("never ends a shown line inside a word, and never prints three typed full stops", () => {
    for (const one of ROWS)
      for (const line of lineCandidates(one)) {
        expect(one.say.startsWith(line.words)).toBe(true);
        expect(LETTER.test(one.say.charAt(line.words.length))).toBe(false);
        expect(lineText(line)).not.toContain("...");
      }
  });

  it("ends a first sentence that leaves words behind in its stop, a no-break space and one ellipsis (7.7, Ruling B)", () => {
    const quarter = row("Will you hit the quarter");
    const line = startLine(quarter, (one) => one.form !== "whole");
    expect(line).toEqual({ form: "sentence", words: "Are we going to hit the quarter?" });
    expect(lineText(line)).toBe("“Are we going to hit the quarter?\u00a0…”");
  });

  it("shows an ellipsis exactly when the shown words are fewer than the row's (7.7, Ruling B)", () => {
    for (const one of ROWS.filter((each) => each.whole))
      for (const line of lineCandidates(one)) {
        const fewer = line.words.length < one.say.trim().length;
        expect(lineText(line).includes("…")).toBe(fewer);
      }
  });

  it("asks the fit about each line with its ellipsis", () => {
    const asked: string[] = [];
    startLine(row("Will you hit the quarter"), (one) => {
      asked.push(lineText(one));
      return false;
    });
    expect(asked[1]).toBe("“Are we going to hit the quarter?\u00a0…”");
  });

  it("gives Card charges cleaned up two breaks, longest first (7.7, Ruling B)", () => {
    expect(row("Card charges cleaned up").ends).toEqual([
      "A bunch of my Ramp card charges are missing memos",
      "A bunch of my Ramp card charges",
    ]);
  });
});
