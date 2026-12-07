// How many lines of an email an approval card on Needs you shows before "Show the whole email".
const LINE_CHARS = 93;
const SHOWN_LINES = 3;

export function longerThanShown(body: string): boolean {
  const shown = body
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .reduce((lines, line) => lines + Math.ceil(line.length / LINE_CHARS), 0);
  return shown > SHOWN_LINES;
}
