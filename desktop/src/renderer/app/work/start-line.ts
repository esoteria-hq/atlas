// The line a start key shows at rest: the longest of its candidate lines that fits two lines.
import type { Starter } from "./areas";

/** `blank`: a start the user finishes; `made`: when it last made something; `none`: no line. */
export type LineForm = "blank" | "whole" | "sentence" | "break" | "word" | "made" | "none";

export interface StartLine {
  form: LineForm;
  words: string;
}

const LEAST_WORDS = 3;
const SHORT_WORD = 3;

const NONE: StartLine = { form: "none", words: "" };

function firstSentence(say: string): string | null {
  const end = /[.?!](?=\s)/.exec(say);
  return end ? say.slice(0, end.index + 1) : null;
}

const letters = (word: string) => word.replace(/[^\p{L}\p{N}']/gu, "").length;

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
    ...(ends.length ? [] : wordCuts(sentence ?? say)).map((words) => ({
      form: "word" as const,
      words,
    })),
  ];
}

/** The first line that `fits`, longest first; with no layout to ask, the longest. */
export function startLine(
  starter: Pick<Starter, "say" | "whole" | "ends">,
  fits: (line: StartLine) => boolean,
): StartLine {
  const candidates = lineCandidates(starter);
  if (!starter.whole) return candidates[0] ?? NONE;
  return candidates.find(fits) ?? NONE;
}

export const isShortened = (line: StartLine): boolean =>
  line.form === "sentence" || line.form === "break" || line.form === "word";

/** A line in curly quotes, a shortened one ending in a no-break space and one ellipsis. */
export function lineText(line: StartLine): string {
  if (line.form === "none") return "";
  if (line.form === "made") return line.words;
  if (line.form === "blank") return `“${line.words}`;
  return `“${line.words}${isShortened(line) ? "\u00a0…" : ""}”`;
}
