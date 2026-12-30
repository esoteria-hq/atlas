// A card's about line: where an Atlas card's work came from, with Open to its app item in its app.
import type { ReactNode } from "react";
import type {
  ArtifactView,
  CardAbout,
  ExecutionCard,
  ExecutionOrigin,
  ExecutionOriginKind,
} from "../../contract/generated";
import { PRESS_ROOM } from "./ui/press-room";
import { cn } from "../lib/utils";

/** Where an Atlas card's work came from: its about line, what started it, and Atlas's estimate
 * of its worth, which an approval card it prepared with no deal behind it carries. */
export type CardFrom = Pick<ExecutionCard, "about" | "origin"> &
  Partial<Pick<ExecutionCard, "estimate">> & {
    readonly files?: readonly ArtifactView[] | undefined;
  };

export type AboutOf = { about?: CardAbout | null; origin?: ExecutionOrigin };

const ORIGIN_WORDS: Record<ExecutionOriginKind, string> = {
  routine: "A routine",
  rep: "Your ask", // allow-word: rep (the stored origin kind)
  check: "Atlas's check",
  follow: "Atlas's follow-up",
  event: "An app's change",
  connection: "Your apps",
};

/** The about line's words, which both its forms read: a few words, never a sentence; the user's
 * routine by its name, the app item by its app and short reference, else its origin's words. */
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

export function aboutLine(about?: CardAbout | null, origin?: ExecutionOriginKind): ReactNode {
  const said = aboutSaid(about, origin);
  if (!said) return null;
  const { routine, on, own, whole, link, app } = said;
  return (
    <span className="flex min-w-0 items-center gap-1.5">
      {routine && <span className="truncate font-medium text-ink-2">{routine}</span>}
      {own && <span className="truncate">{own}</span>}
      {routine && on && <span aria-hidden="true">·</span>}
      {on && (
        <span className="min-w-0 truncate" title={whole}>
          {on}
        </span>
      )}
      {link && (
        <a
          href={link}
          target="_blank"
          rel="noreferrer"
          aria-label={`Open in ${app}`}
          className={cn(
            PRESS_ROOM,
            "flex-none font-medium text-ink-2 underline decoration-hair underline-offset-[3px] hover:text-ink hover:decoration-ink",
          )}
        >
          Open
        </a>
      )}
    </span>
  );
}

/** A row opened in place keeps its card's way to the app item: the about line, only when it carries
 * that item's Open. */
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
