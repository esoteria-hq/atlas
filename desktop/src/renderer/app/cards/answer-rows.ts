// How a question's answers stand: side by side in one row where they fit, in two or three even rows
// where they don't, and one to a row when their words are long or the card is narrow.

interface AnswerWords {
  words: string;
  detail?: string | undefined;
}

const GAP = 4;
/** A letter's width in an answer's words and in its detail, and the room either side of them. */
const WORDS_PX = 8.4;
const DETAIL_PX = 6.4;
const SIDES = 28;
const LEAST = 112;
/** The lines an answer may take before it wants a wider tile. */
const WORDS_LINES = 2.3;
const DETAIL_LINES = 3.4;
const MOST_ROWS = 3;

const longestWord = (words: string) =>
  Math.max(0, ...words.split(/\s+/).map((word) => word.length));

const leastWidth = ({ words, detail = "" }: AnswerWords) =>
  Math.max(
    LEAST,
    SIDES + longestWord(words) * WORDS_PX,
    SIDES + (words.length * WORDS_PX) / WORDS_LINES,
    SIDES + (detail.length * DETAIL_PX) / DETAIL_LINES,
  );

/** How many answers stand in each row, in a tray `width` wide (0: not measured yet, one row). */
export function answerRows(answers: readonly AnswerWords[], width: number): readonly number[] {
  const count = answers.length;
  if (width === 0) return [count];
  const least = Math.max(...answers.map(leastWidth));
  const fits = (across: number) => width >= across * least + (across - 1) * GAP;
  for (let rows = 1; rows <= MOST_ROWS; rows++) {
    const across = Math.ceil(count / rows);
    if (rows > 1 && across < 2) break;
    // Three as two and one is a gap, not a shape.
    if (rows > 1 && count < 4) break;
    if (fits(across)) return evenly(count, rows);
  }
  return Array.from({ length: count }, () => 1);
}

const evenly = (count: number, rows: number) =>
  Array.from({ length: rows }, (_, row) => Math.floor(count / rows) + (row < count % rows ? 1 : 0));
