// The line a start key shows at rest (DESIGN-ROUND-START-TILES 7.1, rulings 2 and 3, as 7.7 Ruling
// B restates 3). A start the user finishes draws its words and a drawn blank, never dots. A whole
// start shows the longest of these that fits its two lines: every word, with no ellipsis; else, each
// then a no-break space and one ellipsis, its first sentence with its own stop, a break the table
// chose (`ends`), or the most whole words of its first sentence (rule 4); else no line. So no
// ellipsis means every word of the row is on the key, and an ellipsis means the press carries more.
// Only characters end a line: no clamp or truncation is set on it.
import type { Starter } from "./areas";

/** Which rule gave a line: `blank` for a start the user finishes, `made` for when it last made
 * something (the key's own line), `none` when no line is drawn. */
export type LineForm = "blank" | "whole" | "sentence" | "break" | "word" | "made" | "none";

export interface StartLine {
  form: LineForm;
  /** The row's own words shown, from its first character, without quotes or ellipsis. */
  words: string;
}

/** The fewest words rule 4 shows; fewer and no line is drawn. */
const LEAST_WORDS = 3;
/** A last word this short or shorter is stepped back past (rule 4). */
const SHORT_WORD = 3;

const NONE: StartLine = { form: "none", words: "" };

/** The first sentence of `say`, ending in its own stop or question mark, when `say` has more. */
function firstSentence(say: string): string | null {
  const end = /[.?!](?=\s)/.exec(say);
  return end ? say.slice(0, end.index + 1) : null;
}

const letters = (word: string) => word.replace(/[^\p{L}\p{N}']/gu, "").length;

/** Rule 4: the most whole words of the first sentence, longest first, each stepped back past a last
 * word of three letters or fewer, a trailing comma dropped, three words at least. */
function wordCuts(sentence: string): string[] {
  const words = sentence.split(" ").filter(Boolean);
  const cuts: string[] = [];
  for (let n = words.length - 1; n >= LEAST_WORDS; n -= 1) {
    const kept = words.slice(0, n);
    while (kept.length && letters(kept.at(-1) ?? "") <= SHORT_WORD) kept.pop();
    if (kept.length < LEAST_WORDS) continue;
    const cut = kept.join(" ").replace(/,$/, "");
    if (!cuts.includes(cut)) cuts.push(cut);
  }
  return cuts;
}

/** Every line `starter` may show, longest first. */
export function lineCandidates(starter: Pick<Starter, "say" | "whole" | "ends">): StartLine[] {
  if (!starter.whole) return [{ form: "blank", words: starter.say.trimEnd() }];
  const say = starter.say.trim();
  const sentence = firstSentence(say);
  const ends = starter.ends ?? [];
  return [
    { form: "whole", words: say },
    ...(sentence ? [{ form: "sentence" as const, words: sentence }] : []),
    ...ends.map((words) => ({ form: "break" as const, words })),
    // Rule 4 is for a start with no chosen breaks (one the engine serves later).
    ...(ends.length ? [] : wordCuts(sentence ?? say)).map((words) => ({
      form: "word" as const,
      words,
    })),
  ];
}

/** The first of `starter`'s lines that `fits` its two lines, tried longest first; with no layout to
 * ask, every line fits and the longest shows. A start the user finishes always shows its blank. */
export function startLine(
  starter: Pick<Starter, "say" | "whole" | "ends">,
  fits: (line: StartLine) => boolean,
): StartLine {
  const candidates = lineCandidates(starter);
  if (!starter.whole) return candidates[0] ?? NONE;
  return candidates.find(fits) ?? NONE;
}

/** Whether a line shows fewer words than its row: every whole start's line but `whole`. */
export const isShortened = (line: StartLine): boolean =>
  line.form === "sentence" || line.form === "break" || line.form === "word";

/** A line as its characters: in curly quotes, a shortened one ending in a no-break space and one
 * ellipsis. A blank's line is its words alone: the key draws the blank and the closing quote. */
export function lineText(line: StartLine): string {
  if (line.form === "none") return "";
  if (line.form === "made") return line.words;
  if (line.form === "blank") return `“${line.words}`;
  return `“${line.words}${isShortened(line) ? "\u00a0…" : ""}”`;
}
