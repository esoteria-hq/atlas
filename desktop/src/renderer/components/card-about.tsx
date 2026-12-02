// A card's about line: where an Atlas card's work came from, in a few words, with Open to its app
// item in its app.
import type { ReactNode } from "react";
import type {
  CardAbout,
  ExecutionCard,
  ExecutionOrigin,
  ExecutionOriginKind,
} from "../../contract/generated";

/** Where an Atlas card's work came from: its about line, what started it, and Atlas's estimate
 * of its worth, which an approval card it prepared with no deal behind it carries. */
export type CardFrom = Pick<ExecutionCard, "about" | "origin"> &
  Partial<Pick<ExecutionCard, "estimate">>;

/** What a card's about line reads: where it came from, and what started its work when that is
 * known. */
export type AboutOf = { about?: CardAbout | null; origin?: ExecutionOrigin };

/** Where work of each origin came from, in a few words, when neither its routine nor its app item
 * names it: every origin says something, so no Atlas card's top line is a lone icon (live
 * 2026-11-07, Atlas's own check). A new origin fails the typecheck until it has its words. */
const ORIGIN_WORDS: Record<ExecutionOriginKind, string> = {
  routine: "A routine",
  rep: "Your ask", // allow-word: rep (the stored origin kind)
  check: "Atlas's check",
  follow: "Atlas's follow-up",
  event: "An app's change",
  connection: "Your apps",
};

/** The about line's words, the one builder both its forms read: where the card came from, in a
 * few words, never a sentence (live 2026-10-22: an issue's whole title ran the line off the card).
 * The user's routine by its name; the app item by its app and short reference ("Linear · ESO-92"),
 * with Open, its whole title on hover; else its origin's words (`ORIGIN_WORDS`). */
export function aboutSaid(about?: CardAbout | null, origin?: ExecutionOriginKind) {
  const routine = about?.routine ? `${about.routine} routine` : null;
  const item = about?.item;
  const on = item ? [item.app, item.ref].filter(Boolean).join(" · ") : null;
  const own = !routine && !on && origin ? ORIGIN_WORDS[origin] : null;
  const whole = item && item.title !== item.app ? item.title : undefined;
  return routine || on || own
    ? { routine, on, own, whole, link: item?.link, app: item?.app }
    : null;
}

/** Where an Atlas card's work came from, with Open to its app item in its app. */
export function aboutLine(about?: CardAbout | null, origin?: ExecutionOriginKind): ReactNode {
  const said = aboutSaid(about, origin);
  if (!said) return null;
  const { routine, on, own, whole, link, app } = said;
  return (
    <span className="flex min-w-0 items-center gap-1.5">
      {routine && <span className="truncate">{routine}</span>}
      {own && <span className="truncate">{own}</span>}
      {routine && on && <span aria-hidden="true">·</span>}
      {on && (
        <span className="min-w-0 truncate" title={whole}>
          {on}
        </span>
      )}
      {link && (
        // Main opens it in its app or the user's browser (windows.ts), never in this window.
        <a
          href={link}
          target="_blank"
          rel="noreferrer"
          aria-label={`Open in ${app}`}
          className="flex-none text-ink underline decoration-hair underline-offset-[3px] hover:decoration-ink"
        >
          Open
        </a>
      )}
    </span>
  );
}

/** A row opened in place (Home's Today's output) keeps its card's way to the app item the work came
 * from: the about line, said again only when it carries that item's Open; the row says it in words
 * alone. */
export function CardAboutOpen({ from }: { from: CardFrom }) {
  const said = aboutSaid(from.about, from.origin.kind);
  if (!said?.link) return null;
  return (
    <div className="flex min-w-0 text-faint leading-4 text-ink-3">
      {aboutLine(from.about, from.origin.kind)}
    </div>
  );
}

/** The about line in words alone, for a row that stands for the card. */
export function aboutWords({ about, origin }: CardFrom): string | null {
  const said = aboutSaid(about, origin.kind);
  return said ? [said.routine, said.on, said.own].filter(Boolean).join(" · ") : null;
}
