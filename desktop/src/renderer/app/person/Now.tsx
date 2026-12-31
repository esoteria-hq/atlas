// What waits at now with whoever a page is about, a tile each side by side, with the key that sees
// to it: the draft that needs a yes, the reply they wait for, today's meeting, what is owed.
import type { CSSProperties, ReactNode } from "react";
import type { CalendarMeeting } from "../../api/meetings";
import type { PersonReminder } from "../../api/person";
import type { PageOwed, RolodexPage } from "../../api/rolodex-pages";
import type { IconName } from "../../components/icon";
import { Plate } from "../../components/plate";
import { SayingBars, useSaid } from "../../components/say";
import { Button } from "../../components/ui/button";
import { WorkingDots } from "../../components/working-dots";
import { noonOf, type Zone } from "../../lib/day-clock";
import { clockIn } from "../../lib/time";
import { CutWords } from "../../components/cut-words";
import { AppLogo, logoIdOf } from "../approvals";
import {
  type CardNeed,
  dayName,
  daysFrom,
  draftWords,
  isAllDay,
  isOn,
  meetingName,
  startOf,
} from "../calendar";
import { dueWords } from "../rolodex";
import { reminderWhen } from "./reminder-words";

export interface NowFacts {
  page: RolodexPage;
  drafts: readonly CardNeed[];
  /** The next one with them, whenever it is. */
  meeting: CalendarMeeting | null;
  reminder: PersonReminder | null;
  now: number;
  /** The day being lived, as days are counted. */
  dayStart: number;
  zone: string | undefined;
  /** What Atlas has just been handed about them, by its words (`asked.ts`). */
  underWay: (what: string) => boolean;
}

interface NowMoves {
  review: (need: CardNeed) => void;
  openMeeting: (m: CalendarMeeting) => void;
  cancelReminder: () => void;
  doIt: (owed: PageOwed) => void;
  reply: () => void;
  /** What is owed under the pointer, so its day on the line lights; null as it leaves. */
  light: (owed: PageOwed | null) => void;
}

export const REPLY = "Draft a reply";

type Wait =
  | { key: string; kind: "draft"; need: CardNeed }
  | { key: string; kind: "reply" }
  | { key: string; kind: "meeting"; meeting: CalendarMeeting }
  | { key: string; kind: "reminder"; reminder: PersonReminder }
  | { key: string; kind: "owed"; owed: PageOwed };

const isToday = (m: CalendarMeeting, now: number, zone: Zone) =>
  daysFrom(startOf(m, zone), now, zone) <= 0;
const reminderToday = (reminder: PersonReminder, now: number, zone: Zone) =>
  daysFrom(noonOf(reminder.day, zone), now, zone) <= 0;

/** What stands at now, the most pressing first; what is only ahead is on the line itself. */
export function waitsOf({ page, drafts, meeting, reminder, now, zone }: NowFacts): Wait[] {
  const soonest = [...page.owes].sort(
    (a, b) =>
      Number(a.who !== "user") - Number(b.who !== "user") ||
      (a.due ?? "9999").localeCompare(b.due ?? "9999"),
  );
  return [
    ...drafts.map((need): Wait => ({ key: need.key, kind: "draft", need })),
    ...(page.entry.waiting_on_user && drafts.length === 0
      ? [{ key: "reply", kind: "reply" } as const]
      : []),
    ...(meeting && isToday(meeting, now, zone)
      ? [{ key: `meeting:${meeting.id}`, kind: "meeting", meeting } as const]
      : []),
    ...(reminder && reminderToday(reminder, now, zone)
      ? [{ key: `reminder:${reminder.id}`, kind: "reminder", reminder } as const]
      : []),
    ...soonest.map((owed, i): Wait => ({ key: `owed:${i}:${owed.what}`, kind: "owed", owed })),
  ];
}

const TILE = { width: 208, height: 108, tallest: 136, gap: 8 };

/** How much of the ground some waiting things take, side by side in a row, or in two past two. */
export function nowSize(
  count: number,
  /** What there is for them, in px, where the ground's height is given. */
  room = 0,
): { width: number; height: number; tile: number } {
  if (count === 0) return { width: 2, height: 0, tile: TILE.height };
  const rows = count > 2 ? 2 : 1;
  const tile = Math.max(
    TILE.height,
    Math.min(TILE.tallest, Math.floor((room - (rows - 1) * TILE.gap) / rows)),
  );
  const across = Math.ceil(count / rows);
  return {
    width: across * TILE.width + (across - 1) * TILE.gap,
    height: rows * tile + (rows - 1) * TILE.gap,
    tile,
  };
}

function Tile({
  icon,
  logo = null,
  yours = true,
  detail,
  end,
  onLight,
  children,
}: {
  icon: IconName;
  /** The app it goes out in, whose own mark it wears. */
  logo?: string | null;
  /** The user's move, so its icon is amber. */
  yours?: boolean;
  detail?: ReactNode;
  end?: ReactNode;
  onLight?: ((on: boolean) => void) | undefined;
  children: ReactNode;
}) {
  return (
    <li
      onPointerEnter={() => onLight?.(true)}
      onPointerLeave={() => onLight?.(false)}
      onFocus={() => onLight?.(true)}
      onBlur={() => onLight?.(false)}
      data-light={yours ? "amber" : undefined}
      className="leaf wait-tile"
    >
      <span className="flex min-w-0 items-start gap-2.5">
        {logo ? (
          <span className="wait-logo">
            <AppLogo id={logo} className="size-[18px]" />
          </span>
        ) : (
          <Plate icon={icon} light={yours ? "amber" : null} tone={yours ? "ink" : "paper"} />
        )}
        <span className="min-w-0 flex-1 self-center text-body leading-[1.3] font-medium [overflow-wrap:anywhere] text-ink">
          {children}
        </span>
      </span>
      <span className="mt-auto flex h-[30px] min-w-0 items-center justify-between gap-2">
        <span className="min-w-0 truncate text-meta text-ink-3">{detail}</span>
        {end}
      </span>
    </li>
  );
}

/** What a key becomes once Atlas has been handed the thing. */
const UnderWay = ({ children }: { children: string }) => (
  <span role="status" className="flex flex-none items-center gap-2 text-meta text-ink-2">
    {children}
    <WorkingDots />
  </span>
);

export function Now({
  facts,
  waits,
  tile = TILE.height,
  moves,
}: {
  facts: NowFacts;
  waits: readonly Wait[];
  /** How tall each stands, in px. */
  tile?: number;
  moves: NowMoves;
}) {
  const { now, dayStart, zone, underWay } = facts;
  const meeting = waits.find((wait) => wait.kind === "meeting")?.meeting;
  const yours = waits.find(
    (wait) => wait.kind === "owed" && wait.owed.who === "user" && !wait.owed.lapsed,
  );
  const first = yours?.kind === "owed" ? yours.owed : undefined;
  const waiting = useSaid([
    ...(meeting
      ? [
          {
            words: "Open the meeting",
            run: () => moves.openMeeting(meeting),
            effect: "goes" as const,
            doing: "Opening the meeting",
          },
        ]
      : []),
    ...(first && !underWay(first.what)
      ? [
          {
            words: "Do it",
            run: () => moves.doIt(first),
            effect: "changes" as const,
            doing: "Handing it to Atlas",
          },
        ]
      : []),
  ]);
  const styles: CSSProperties & Record<"--tile", string> = { "--tile": `${tile}px` };
  const tileOf = (wait: Wait): ReactNode => {
    if (wait.kind === "draft") {
      const { icon, title, sort } = draftWords(wait.need);
      return (
        <Tile
          key={wait.key}
          icon={icon}
          logo={logoIdOf(wait.need.part.card)}
          detail={sort}
          end={
            <Button
              size="sm"
              variant="quiet"
              aria-label={`Review: ${title}`}
              onClick={() => moves.review(wait.need)}
            >
              Review
            </Button>
          }
        >
          <span data-content="">
            <CutWords>{title}</CutWords>
          </span>
          <span className="sr-only">, waits for your yes</span>
        </Tile>
      );
    }
    if (wait.kind === "reply")
      return (
        <Tile
          key={wait.key}
          icon="mail"
          end={
            underWay(REPLY) ? (
              <UnderWay>Drafting</UnderWay>
            ) : (
              <Button size="sm" variant="quiet" onClick={moves.reply}>
                Draft a reply
              </Button>
            )
          }
        >
          Waiting for your reply
        </Tile>
      );
    if (wait.kind === "meeting")
      return (
        <Tile
          key={wait.key}
          icon="cal"
          detail={whenWords(wait.meeting, now, zone)}
          end={
            <Button
              size="sm"
              variant="quiet"
              aria-label="Open the meeting"
              onClick={() => moves.openMeeting(wait.meeting)}
            >
              Open
            </Button>
          }
        >
          <span data-content="">
            <CutWords>{meetingName(wait.meeting)}</CutWords>
          </span>
        </Tile>
      );
    if (wait.kind === "reminder")
      return (
        <Tile
          key={wait.key}
          icon="bell"
          detail={reminderWhen(wait.reminder, zone)}
          end={
            <Button
              size="sm"
              variant="ghost"
              aria-label="Cancel the reminder"
              onClick={moves.cancelReminder}
            >
              Cancel
            </Button>
          }
        >
          <CutWords>{wait.reminder.what}</CutWords>
        </Tile>
      );
    const { owed } = wait;
    const mine = owed.who === "user";
    const due = owed.due ? dueWords(owed.due, dayStart, zone) : null;
    return (
      <Tile
        key={wait.key}
        icon={mine ? "flag" : "clock"}
        yours={mine && !owed.lapsed}
        detail={
          mine
            ? due
              ? capital(due)
              : "You owe this"
            : ["They owe you", due].filter(Boolean).join(", ")
        }
        onLight={owed.due ? (on) => moves.light(on ? owed : null) : undefined}
        end={
          mine &&
          !owed.lapsed &&
          (underWay(owed.what) ? (
            <UnderWay>On it</UnderWay>
          ) : (
            <Button
              size="sm"
              variant="quiet"
              aria-label={owed === first ? "Do it" : `Do it: ${owed.what}`}
              title="Hand it to Atlas"
              onClick={() => moves.doIt(owed)}
            >
              Do it
            </Button>
          ))
        }
      >
        <span data-content="">
          <CutWords>{capital(owed.what)}</CutWords>
        </span>
        {mine && <span className="sr-only">, you owe this</span>}
      </Tile>
    );
  };
  return (
    <section
      aria-label="Now"
      className="now-tiles"
      data-rows={waits.length > 2 ? 2 : 1}
      style={styles}
    >
      <ul className="contents">{waits.map(tileOf)}</ul>
      {waiting.length > 0 && (
        <div className="now-saying">
          <SayingBars waiting={waiting} />
        </div>
      )}
    </section>
  );
}

const capital = (words: string) => words.charAt(0).toUpperCase() + words.slice(1);

function whenWords(m: CalendarMeeting, now: number, zone: string | undefined): string {
  if (isOn(m, now)) return "On now";
  const day = dayName(startOf(m, zone), now, zone);
  return isAllDay(m) ? `${day}, all day` : `${day} at ${clockIn(startOf(m, zone), zone)}`;
}
