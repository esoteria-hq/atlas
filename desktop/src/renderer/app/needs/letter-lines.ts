// How many lines of an email an approval card on Needs you shows before "Show the whole email".
const LINE_CHARS = 93;
/** The lines of a letter Home shows before "Show the whole email". */
const SHOWN_LINES = 3;

/** Whether a letter fills more than the lines Home shows: each line of words takes the lines it
 * wraps to (blank lines between paragraphs show none). Live 2026-10-20 a three-line email offered
 * "Show the whole email". */
export function longerThanShown(body: string): boolean {
  const shown = body
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .reduce((lines, line) => lines + Math.ceil(line.length / LINE_CHARS), 0);
  return shown > SHOWN_LINES;
}
