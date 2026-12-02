// R133 (RULINGS-R5-VERDICT, checkpoint 13): a word is the user's content when it comes from their
// data and would differ on another record; everything else on the page is Atlas's own. The test is
// in the markup: content sits inside an element marked `data-content`. A line Atlas writes as one
// string (Calendar's) marks the parts that are content here: the names it was given and every
// time it names ("Fri Nov 13", "2:30 pm").
import { Fragment, type ReactNode } from "react";

/** A meeting's time as the window prints it: a clock ("2:30 pm", "9 am", "14:30") or a day
 * ("Fri Nov 13"). */
const CLOCK = String.raw`(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}|\d{1,2}(?::\d{2})?\s?(?:am|pm)|\d{1,2}:\d{2}`;

const escape = (words: string) => words.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** `text` with each of `names` and each clock time in it wrapped in a `data-content` span. */
export function withContent(text: string, names: readonly string[]): ReactNode {
  const said = [...new Set(names.filter((name) => name.trim().length > 0))]
    .sort((a, b) => b.length - a.length)
    .map(escape);
  const pattern = new RegExp(`(${[...said, CLOCK].join("|")})`, "gi");
  const parts = text.split(pattern);
  if (parts.length === 1) return text;
  return parts.map((part, i) =>
    i % 2 === 1 ? (
      <span key={i} data-content="">
        {part}
      </span>
    ) : (
      <Fragment key={i}>{part}</Fragment>
    ),
  );
}
