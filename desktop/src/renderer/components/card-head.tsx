// A card's head: its plate in the margin, the line that says where it came from, its title, and at
// the end its pill and the key that shuts it.
import { createContext, type ReactNode, use } from "react";
import type { Light } from "../lib/lights";
import { cn } from "../lib/utils";
import { type AboutOf, aboutLine } from "./card-about";
import { Icon, type IconName } from "./icon";
import { lightOfIcon } from "./icon-light";
import { Plate } from "./plate";
import { Button } from "./ui/button";

/** What a card is, as its top line names it; an approval card names its own kind or app. Work that
 * waits on the user's fix is never "Stuck" (the user, 2026-10-22): it reads Paused, or Reconnect or
 * Connect when the fix is an app. */
export const CARD_KIND = {
  stuck: "Paused",
  limit: "Plan limit",
  reconnect: "Reconnect",
  question: "Question",
  result: "Found",
  connect: "Connect",
  routine: "Routine",
  codingJob: "Coding job",
} as const;

const OWN_KINDS: ReadonlySet<string> = new Set([
  ...Object.values(CARD_KIND),
  "Sign-in",
  "Retry",
  "Check-in",
]);

/** Whether the card is the one the light is on, whatever its keys do: its plate is the ink one. */
export const CardLeads = createContext(false);

/** What shuts the card, for the key at its head's end. */
export const HeadCloses = createContext<(() => void) | null>(null);

/** A card's kind word, never empty, so every top line names what its card is. */
export type KindWord<T extends string = string> = T extends "" ? never : T;

/** The card's top line, built here for every card: its icon, its
 * source and what it is (its kind word, always), where it came from (outside a chat: its routine,
 * its app item, else its origin's words, `ORIGIN_WORDS`), and at the end its pill (`tag`: its money
 * while it waits, `app/approvals/CategoryTag.tsx`, else its state, `CardStatePill`; `pillSays`
 * decides both). No card shows a time (the user, 2026-11-06). `meta`
 * says more of the kind where no about line does ("Atlas proposes"). */
export function CardHead<K extends string>({
  icon,
  source,
  kind,
  from,
  meta,
  tag,
  mark,
  title,
  plain = false,
  light: given,
}: {
  icon: IconName;
  /** Its ink, where it isn't its icon's: amber for the user's move. */
  light?: Light | undefined;
  /** The app's own logo, on the plate in the icon's place. */
  mark?: ReactNode;
  /** The card's title (`CardHeading`), drawn here: under the line, or in its place when `plain`. */
  title?: ReactNode;
  /** The plate or the title already says what the card is, so the line is read and not drawn unless
   * it says where the card came from. */
  plain?: boolean;
  /** The app or site it acts in ("Salesforce"), before its kind: "Salesforce · Auto Review". */
  source?: string | undefined;
  kind: KindWord<K>;
  /** Where the card came from, outside a chat; none inside one. */
  from?: AboutOf | null | undefined;
  meta?: ReactNode | undefined;
  tag?: ReactNode | undefined;
}) {
  const came = aboutLine(from?.about, from?.origin?.kind);
  const closes = use(HeadCloses);
  const said = came ?? (meta && <span className="min-w-0 truncate">{meta}</span>);
  // Atlas's own kind word shows only when nothing says where the work came from
  // (docs/adr/2026-11-06-cards-say-each-thing-once.md).
  const named = source
    ? [source, kind].filter(Boolean).join(" · ")
    : came && OWN_KINDS.has(kind)
      ? ""
      : kind;
  const alone = plain && !said && !!title;
  const light = given ?? lightOfIcon(icon) ?? "lake";
  const ends = (tag || closes) && (
    <span className={cn("ml-auto flex flex-none items-center gap-2", alone ? "order-2" : "-my-1")}>
      {tag && (
        <span data-card-tag="" className="contents">
          {tag}
        </span>
      )}
      {closes && (
        <Button
          size="icon-xs"
          variant="ghost"
          aria-label="Close card"
          title="Close (Esc)"
          onClick={closes}
        >
          <Icon name="down" size="s" className="rotate-180" />
        </Button>
      )}
    </span>
  );
  if (alone)
    return (
      <div
        data-card-top=""
        data-plain=""
        className="relative flex min-h-10 min-w-0 items-center gap-3 @max-[440px]/card:min-h-7"
      >
        <HangingPlate icon={icon} mark={mark} light={light} folds />
        {named && <span className="sr-only select-none">{named}</span>}
        {ends}
        <div className="order-1 min-w-0 flex-1">{title}</div>
      </div>
    );
  return (
    <>
      <div
        data-card-top=""
        className="relative flex min-h-4 min-w-0 items-center gap-1.5 text-faint leading-4 text-ink-3 select-none"
      >
        <HangingPlate icon={icon} mark={mark} light={light} />
        {named && <span className="flex-none">{named}</span>}
        {named && said && <span aria-hidden="true">·</span>}
        {said}
        {ends}
      </div>
      {title}
    </>
  );
}

/** The plate alone, for a card whose title says what it is with no line over it (a question asked
 * in its chat): the title stands level with the plate's middle. */
export function CardMark({ icon }: { icon: IconName }) {
  return (
    <div data-card-mark="" className="relative -mb-2.5 h-0">
      <HangingPlate icon={icon} light={lightOfIcon(icon) ?? "lake"} />
    </div>
  );
}

function HangingPlate({
  icon,
  mark,
  light,
  folds = false,
}: {
  icon: IconName;
  mark?: ReactNode;
  light: Light;
  /** On a card too narrow for the margin it stands small before the title. */
  folds?: boolean;
}) {
  const leads = use(CardLeads);
  return (
    <span
      aria-hidden="true"
      data-card-plate=""
      className={cn(
        "group absolute top-0 -left-14",
        folds
          ? "@max-[440px]/card:static @max-[440px]/card:flex-none @max-[440px]/card:self-start @max-[440px]/card:[&_svg]:size-4 @max-[440px]/card:[&>*]:size-7 @max-[440px]/card:[&>*]:rounded-[6px]"
          : "@max-[440px]/card:hidden",
      )}
    >
      {mark ? (
        <span
          data-plate={leads ? "deep" : "light"}
          data-light={light}
          className="plate relative grid size-10 place-items-center rounded-[10px]"
        >
          {mark}
        </span>
      ) : (
        <Plate icon={icon} light={light} size="m" tone={leads ? "ink" : "paper"} />
      )}
    </span>
  );
}

export function CardHeading({
  said,
  children,
}: {
  /** The title in one line, where it is drawn on two. */
  said?: string | undefined;
  children: ReactNode;
}) {
  return (
    <h3
      aria-label={said}
      className="m-0 text-title font-medium tracking-[-0.012em] text-balance text-ink select-text [overflow-wrap:anywhere]"
    >
      {children}
    </h3>
  );
}

export function CardSub({ children }: { children: ReactNode }) {
  return (
    <p className="m-0 text-meta leading-[18px] text-ink-3 select-text [overflow-wrap:anywhere]">
      {children}
    </p>
  );
}
