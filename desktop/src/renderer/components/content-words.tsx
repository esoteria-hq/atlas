// The user's content, marked `data-content`: words from their data that would differ on another
// record.
import { Fragment, type ReactNode } from "react";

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
