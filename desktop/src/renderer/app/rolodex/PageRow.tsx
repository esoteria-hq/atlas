// One page in the Rolodex: a card while a tab holds few enough to know by sight, a row once it
// holds many. Both lead with who or what it is and say how things stand with them.
import { useQuery } from "@tanstack/react-query";
import { type FocusEvent, type ReactNode, useState } from "react";
import type { CalendarMeeting } from "../../api/meetings";
import {
  type PageOwed,
  type RolodexPageEntry,
  rolodexPageQuery,
  useRolodexApi,
} from "../../api/rolodex-pages";
import { Money } from "../../components/book-mark";
import { Icon, type IconName } from "../../components/icon";
import { WorkingDots } from "../../components/working-dots";
import { Button } from "../../components/ui/button";
import { ROVING_ROW } from "../../components/use-roving-list";
import { daysFrom, type draftWords, isAllDay, meetingName, startOf } from "../calendar";
import { Face } from "../../components/face";
import { faceLight, type Light } from "../../lib/lights";
import { clockIn, monthDayOf, weekdayOf } from "../../lib/time";
import { cn } from "../../lib/utils";
import { useTimer } from "../../lib/timers";
import { CompanyMark, FaceStack } from "./Faces";
import { fmtAmount, initials } from "./people-words";
import { isCold, stretchOf } from "./rolodex-tabs";
import { Standing } from "./Standing";
import { useAsked } from "../../store/asked";
import { CutWords } from "../../components/cut-words";
import { cardLine, kindInLine, linkName, rowLine, stageWord, touchWords } from "./rolodex-words";
import "./rolodex.css";

interface PageEntryProps {
  entry: RolodexPageEntry;
  now: number;
  zone: string | undefined;
  /** The tab doesn't already say what they are to the user, so the page does. */
  saysKind: boolean;
  onOpen: () => void;
}

const keyProps = ({ entry, now, zone, onOpen }: PageEntryProps) => ({
  type: "button" as const,
  onClick: onOpen,
  ...ROVING_ROW,
  "data-roving-words": entry.name,
  ...(entry.kind === "person" && entry.last_touch
    ? { "aria-description": touchWords(entry, now, zone) }
    : {}),
});

/** A person's own largest deal, or the deal a deal's page is. */
function dealFigure(entry: RolodexPageEntry): string | null {
  const deal = entry.kind === "person" ? entry.open_deal : entry.deal;
  return deal?.amount == null ? null : fmtAmount(deal.amount, deal.currency);
}

function Portrait({ entry, big }: Pick<PageEntryProps, "entry"> & { big: boolean }) {
  if (entry.kind === "company") return <CompanyMark name={entry.name} size={big ? "xl" : "l"} />;
  if (entry.kind !== "person")
    return (
      <Icon
        name={entry.kind === "deal" ? "tag" : "hash"}
        size={big ? "l" : "m"}
        className="flex-none text-ink-2"
      />
    );
  return <Face name={entry.name} initials={initials(entry.name)} size={big ? "xl" : "l"} />;
}

/** What is next with them: read once for every card on the page. */
export interface NextWith {
  /** What waits in Needs you that reaches them. */
  draft: (ReturnType<typeof draftWords> & { card: string }) | null;
  meeting: CalendarMeeting | null;
}

function NextLine({
  icon,
  light,
  end,
  children,
}: {
  icon: IconName;
  light: Light;
  end?: ReactNode;
  children: string;
}) {
  return (
    <span className="flex min-w-0 items-center gap-2.5 text-meta text-ink">
      <span data-light={light} className="kind-ink flex flex-none text-ink-3">
        <Icon name={icon} size="s" solid />
      </span>
      <CutWords lines={1} className="min-w-0 flex-1">
        {children}
      </CutWords>
      {end && <span className="flex-none text-ink-3">{end}</span>}
    </span>
  );
}

/** What a card's key can do about them, from the list itself. */
interface CardMoves {
  /** Opens what waits for a yes. */
  review: (card: string) => void;
  openMeeting: (m: CalendarMeeting) => void;
  open: (entry: RolodexPageEntry) => void;
  /** Hands Atlas something to do with them. */
  ask: (entry: RolodexPageEntry, what: string) => void;
}

/** The hand has rested on a card, or the keyboard is on it: long enough that a pointer crossing the
 * page sets nothing off. */
const RESTS_MS = 90;
function useNear() {
  const [near, setNear] = useState(false);
  const timer = useTimer();
  return {
    near,
    on: {
      onPointerEnter: () => timer.start(RESTS_MS, () => setNear(true)),
      onPointerLeave: () => {
        timer.cancel();
        setNear(false);
      },
      onFocus: () => setNear(true),
      onBlur: (event: FocusEvent<HTMLElement>) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setNear(false);
      },
    },
  };
}

/** What the user owes them first, where their page has been read already: a hand passing over a
 * card never reads a page, since Atlas writes one's overview as it is read. */
function useOwed(entry: RolodexPageEntry): PageOwed | null {
  const page = useQuery({
    ...rolodexPageQuery(useRolodexApi(), { path: entry.path }),
    enabled: false,
  }).data;
  return page?.owes.find((one) => one.who === "user" && !one.lapsed) ?? null;
}

const REPLY = "Draft a reply";
const CHECK_IN = "Draft a check-in";

/** What Atlas is at with them since a key here was pressed, in words; null for nothing. */
function useUnderWay(entry: RolodexPageEntry, owed: PageOwed | null): string | null {
  const asked = useAsked();
  if ([REPLY, CHECK_IN].some((what) => asked(entry.path, what))) return "Drafting";
  return owed && asked(entry.path, owed.what) ? "On it" : null;
}

/** In the state's own place, so the key pressed is seen to have been. */
const UnderWay = ({ children }: { children: string }) => (
  <span role="status" className="flex h-6 items-center gap-2 text-meta text-ink-2">
    {children}
    <WorkingDots />
  </span>
);

/** The one thing to do about them now. */
function actOn(
  entry: RolodexPageEntry,
  { draft, meeting }: NextWith,
  owed: PageOwed | null,
  cold: boolean,
  moves: CardMoves,
): { label: string; run: () => void } | null {
  if (draft) return { label: "Review", run: () => moves.review(draft.card) };
  if (entry.user_owes > 0)
    return owed
      ? { label: "Do it", run: () => moves.ask(entry, owed.what) }
      : { label: "See what", run: () => moves.open(entry) };
  if (entry.waiting_on_user) return { label: REPLY, run: () => moves.ask(entry, REPLY) };
  if (meeting) return { label: "Open meeting", run: () => moves.openMeeting(meeting) };
  if (cold) return { label: "Check in", run: () => moves.ask(entry, CHECK_IN) };
  return null;
}

export function PageCard({
  next,
  clock,
  moves,
  ...props
}: PageEntryProps & { next: NextWith; clock: number; moves: CardMoves }) {
  const { entry, now, zone, saysKind } = props;
  const { near, on } = useNear();
  const owed = useOwed(entry);
  const underWay = useUnderWay(entry, owed);
  const kind =
    entry.kind === "deal"
      ? entry.deal && stageWord(entry.deal.stage)
      : saysKind && entry.kind === "person"
        ? kindInLine(entry)
        : null;
  // Someone Atlas knows only by name still has an address to know them by.
  const line =
    [kind, cardLine(entry)].filter(Boolean).join(" · ") ||
    (entry.kind === "person" ? (entry.emails[0] ?? "") : "");
  const deal = entry.kind === "person" ? entry.open_deal : null;
  const figure = dealFigure(entry);
  const { draft, meeting } = next;
  // One thing next, the most pressing; the rest is on their page.
  const nextLine = draft ? (
    <NextLine icon={draft.icon} light="amber">
      {draft.title}
    </NextLine>
  ) : meeting ? (
    <NextLine icon="cal" light="dawn" end={whenShort(meeting, clock, zone)}>
      {meetingName(meeting)}
    </NextLine>
  ) : (
    deal && (
      <NextLine
        icon="tag"
        light="pine"
        end={<Money book="grow" figure={figure ?? ""} className="text-meta" />}
      >
        {deal.name}
      </NextLine>
    )
  );
  const act = near && !underWay ? actOn(entry, next, owed, isCold(entry, now, zone), moves) : null;
  return (
    <div
      {...on}
      data-walk-item={stretchOf(entry, now, zone) === "turn" ? "amber" : ""}
      data-walk-name={entry.name}
      data-near={near || undefined}
      data-light={faceLight(entry.name)}
      className="leaf person-card"
    >
      <button
        data-raw="row"
        {...keyProps(props)}
        className="relative flex size-full min-w-0 flex-col p-4 text-left"
      >
        <span className="relative flex-none">
          <Portrait entry={entry} big />
        </span>
        <span className="relative mt-3 flex w-full flex-none flex-col">
          <b className="line-clamp-2 text-title leading-[1.25] font-medium [overflow-wrap:anywhere] text-ink [unicode-bidi:plaintext]">
            {entry.name}
          </b>
          {line && <span className="truncate text-meta leading-[20px] text-ink-3">{line}</span>}
        </span>
        {nextLine && <span className="relative mt-auto w-full flex-none pt-2">{nextLine}</span>}
        <span
          className={cn(
            "relative flex min-h-8 w-full flex-none items-center gap-1.5 pt-2 empty:hidden",
            !nextLine && "mt-auto",
          )}
        >
          {underWay ? (
            <UnderWay>{underWay}</UnderWay>
          ) : (
            <Standing entry={entry} now={now} zone={zone} words={near ? owed?.what : null} />
          )}
          <FaceStack names={entry.people.map(linkName)} />
          {!deal && figure !== null && <Money book="grow" figure={figure} className="text-meta" />}
        </span>
      </button>
      {act && (
        <span className="person-act">
          <Button
            size="sm"
            variant="quiet"
            aria-label={`${act.label}: ${entry.name}`}
            onClick={act.run}
          >
            {act.label}
          </Button>
        </span>
      )}
    </div>
  );
}

/** "Sun 4 pm" this week, "Jan 12" after it. */
function whenShort(m: CalendarMeeting, now: number, zone: string | undefined): string {
  const at = startOf(m, zone);
  const away = daysFrom(at, now, zone);
  if (away > 6) return monthDayOf(at, zone);
  const day = away <= 0 ? "Today" : weekdayOf(at, zone);
  return isAllDay(m) ? day : `${day} ${clockIn(at, zone)}`;
}

/** A row's one key, read for only while the hand is on it. */
function RowAct({
  entry,
  now,
  zone,
  moves,
}: Pick<PageEntryProps, "entry" | "now" | "zone"> & { moves: CardMoves }) {
  const owed = useOwed(entry);
  if (useUnderWay(entry, owed)) return null;
  const act = actOn(entry, { draft: null, meeting: null }, owed, isCold(entry, now, zone), moves);
  if (!act) return null;
  return (
    <span className="person-act">
      <Button
        size="sm"
        variant="quiet"
        aria-label={`${act.label}: ${entry.name}`}
        title={owed?.what}
        onClick={act.run}
      >
        {act.label}
      </Button>
    </span>
  );
}

export function PageRow({ moves, ...props }: PageEntryProps & { moves: CardMoves }) {
  const { entry, now, zone, saysKind } = props;
  const { near, on } = useNear();
  const underWay = useUnderWay(entry, null);
  const kind = saysKind && entry.kind === "person" ? kindInLine(entry) : null;
  const line = [kind, rowLine(entry)].filter(Boolean).join(" · ");
  const figure = entry.kind === "person" ? dealFigure(entry) : null;
  return (
    <div
      {...on}
      data-walk-item={stretchOf(entry, now, zone) === "turn" ? "amber" : ""}
      data-walk-name={entry.name}
      className="person-row"
    >
      <button
        data-raw="row"
        {...keyProps(props)}
        className="flex size-full items-center gap-3 rounded-[10px] px-3 text-left transition-colors duration-150 [@media(hover:hover)]:hover:bg-paper"
      >
        <Portrait entry={entry} big={false} />
        <span className="flex min-w-0 flex-1 flex-col">
          <b className="truncate text-row leading-[20px] font-medium text-ink [unicode-bidi:plaintext]">
            {entry.name}
          </b>
          {line && <span className="truncate text-meta leading-[18px] text-ink-3">{line}</span>}
        </span>
        <span className="flex flex-none items-center justify-end gap-2 empty:hidden">
          {underWay ? (
            <UnderWay>{underWay}</UnderWay>
          ) : (
            <Standing entry={entry} now={now} zone={zone} plain />
          )}
          <FaceStack names={entry.people.map(linkName)} />
          {figure !== null && (
            <Money book="grow" figure={figure} className="min-w-[92px] justify-end text-meta" />
          )}
        </span>
      </button>
      {near && entry.kind === "person" && (
        <RowAct entry={entry} now={now} zone={zone} moves={moves} />
      )}
    </div>
  );
}
