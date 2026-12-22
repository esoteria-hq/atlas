// The chosen day: its date and how far away it is, then its meetings, one open at a time, and
// under them what comes next.
import type { Ref } from "react";
import type { CalendarMeeting } from "../../api/meetings";
import type { Person } from "../../api/people";
import { Icon, type IconName } from "../../components/icon";
import { SectionLabel, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { listKey } from "../../components/long-list";
import { Chip } from "../../components/ui/chip";
import { cn } from "../../lib/utils";
import {
  awayWord,
  dayName,
  daysFrom,
  isOver,
  isAllDay,
  joinable,
  lengthOf,
  meetingName,
  monthName,
  startOf,
  timeOf,
} from "./calendar-words";
import { type DocKey, docsOf } from "./meeting-docs";
import { DealStakePill, FewGuests, ManyGuests, useMe } from "./MeetingGuests";
import { type Guests, guestsOf, shownAs, whoOf } from "./meeting-people";
import { initials } from "../rolodex";

export interface RailMoves {
  toggle: (m: CalendarMeeting) => void;
  join: (m: CalendarMeeting) => void;
  open: (m: CalendarMeeting, doc?: DocKey) => void;
}

export function DayRail({
  date,
  now,
  meetings,
  people,
  open,
  next,
  joined,
  state,
  connected,
  moves,
  rail,
}: {
  date: Date;
  now: number;
  meetings: readonly CalendarMeeting[];
  people: readonly Person[];
  open: CalendarMeeting | null;
  next: CalendarMeeting | null;
  joined: ReadonlySet<string>;
  state: "reading" | "failed" | "ready";
  connected: boolean;
  moves: RailMoves;
  rail?: Ref<HTMLElement>;
}) {
  const away = daysFrom(date.getTime(), now);
  const me = useMe();
  return (
    <aside ref={rail} className="chosen-day" aria-label="The day" tabIndex={-1}>
      <div className="chosen-head">
        <span className="chosen-number">{date.getDate()}</span>
        <span className="chosen-month">
          <span>{date.toLocaleDateString("en-US", { weekday: "long" })}</span>
          <span>
            {monthName(date.getFullYear(), date.getMonth(), "short")} {date.getFullYear()}
          </span>
        </span>
        {away !== 0 && <span className="chosen-away">{awayWord(away)}</span>}
      </div>
      {state === "ready" && meetings.length === 0 ? (
        <p data-day-empty="" className="m-0 text-row text-ink-3">
          {connected ? "Nothing scheduled" : "Atlas can't see your day yet"}
        </p>
      ) : state === "failed" ? (
        <p data-day-empty="" className="m-0 text-row text-ink-3">
          Atlas can&apos;t reach your calendar
        </p>
      ) : (
        <div className="meetings">
          {state === "reading" ? (
            <div className="px-4 py-3.5">
              <Skeleton />
            </div>
          ) : (
            meetings.map((m) => {
              const guests = guestsOf(whoOf(m.attendees, people, me));
              return (
                <MeetingRow
                  key={m.id}
                  m={m}
                  now={now}
                  open={m.id === open?.id}
                  canJoin={joinable(m, now, next)}
                  inCall={joined.has(m.id)}
                  moves={moves}
                  faces={facesOf(guests)}
                  guests={guests}
                  people={people}
                />
              );
            })
          )}
        </div>
      )}
    </aside>
  );
}

const COMING_SHOWN = 4;

const DOC_MARK: Readonly<Record<DocKey, IconName>> = {
  brief: "doc",
  writeUp: "pen",
  transcript: "list",
};

/** The next meetings after the chosen day, each on its day, so a quiet day still says what's on. */
export function ComingUp({
  meetings,
  now,
  people,
  onPick,
}: {
  meetings: readonly CalendarMeeting[];
  now: number;
  people: readonly Person[];
  onPick: (m: CalendarMeeting) => void;
}) {
  const me = useMe();
  if (meetings.length === 0) return null;
  return (
    <section aria-label="Coming up" className="flex flex-col gap-2.5">
      <SectionLabel>Coming up</SectionLabel>
      <ul className="meetings m-0 list-none p-0">
        {meetings.slice(0, COMING_SHOWN).map((m) => {
          const guests = guestsOf(whoOf(m.attendees, people, me));
          const stake = stakeOf(guests);
          return (
            <li key={m.id}>
              <button type="button" data-raw="row" className="coming" onClick={() => onPick(m)}>
                <span className="meeting-time">
                  {dayName(startOf(m), now)}
                  <span className="meeting-length">{timeOf(m)}</span>
                </span>
                <span data-content="" className="meeting-words">
                  <span className="meeting-name">{meetingName(m)}</span>
                  <span className="meeting-who empty:hidden">{withWhom(guests)}</span>
                </span>
                <span className="meeting-stake">
                  {stake?.amount != null && (
                    <DealStakePill amount={stake.amount} currency={stake.currency} />
                  )}
                </span>
                <Icon name="chev" size="xs" className="meeting-chev" />
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** Who it is with in a few words: "Priya Shah, Acme", "Priya Shah and 2 others". */
function withWhom(guests: Guests): string {
  const all = [...guests.known, ...guests.others];
  const [first] = all;
  if (!first) return "";
  const others = all.length - 1;
  if (others > 0) return `${shownAs(first).name} and ${others} other${others === 1 ? "" : "s"}`;
  return [shownAs(first).name, shownAs(first).about].filter(Boolean).join(", ");
}

/** The largest open deal among the guests: what the meeting is worth, at a glance. */
function stakeOf(guests: Guests) {
  return guests.known
    .map((w) => w.person?.profile?.openDeal)
    .filter((deal) => deal?.amount != null)
    .sort((a, b) => (b?.amount ?? 0) - (a?.amount ?? 0))[0];
}

function facesOf(guests: Guests): string[] {
  return [...guests.known, ...guests.others].slice(0, 3).map((w) => initials(shownAs(w).name));
}

function MeetingRow({
  m,
  now,
  open,
  canJoin,
  inCall,
  moves,
  faces,
  guests,
  people,
}: {
  m: CalendarMeeting;
  now: number;
  open: boolean;
  canJoin: boolean;
  inCall: boolean;
  moves: RailMoves;
  faces: readonly string[];
  guests: Guests;
  people: readonly Person[];
}) {
  const whom = open ? "" : withWhom(guests);
  const stake = open ? undefined : stakeOf(guests);
  return (
    <div className={cn("meeting", open && "is-open", isOver(m, now) && "over")} {...listKey(m.id)}>
      <button
        type="button"
        className="meeting-head"
        aria-expanded={open}
        onClick={() => moves.toggle(m)}
      >
        <span data-content="" className="meeting-time">
          {timeOf(m)}
          {!isAllDay(m) && <span className="meeting-length">{lengthOf(m)}</span>}
        </span>
        <span className="faces" aria-hidden="true">
          {faces.map((face, i) => (
            <i key={`${i}:${face}`}>{face}</i>
          ))}
        </span>
        <span data-content="" className="meeting-words">
          <span className="meeting-name">
            {m.flags?.offCalendar && <Icon name="mic" size="xs" className="mr-1 inline" />}
            {meetingName(m)}
          </span>
          {whom && <span className="meeting-who">{whom}</span>}
        </span>
        <span className="meeting-stake">
          {stake?.amount != null && (
            <DealStakePill amount={stake.amount} currency={stake.currency} />
          )}
        </span>
        <Icon name="down" size="xs" className="meeting-chev" />
      </button>
      {open && (
        <div className="meeting-docs">
          {m.flags?.offCalendar && <p className="m-0 text-meta text-ink-3">Not on your calendar</p>}
          <div className="text-meta empty:hidden">
            <ManyGuests
              attendees={m.attendees}
              organizer={m.organizer ?? null}
              people={people}
              few={<FewGuests guests={guests} />}
            />
          </div>
          {docsOf(m, now)
            .filter((doc) => doc.key === "brief" || isOver(m, now) || doc.state !== "later")
            .map((doc) => {
              return (
                <button
                  key={doc.key}
                  type="button"
                  data-doc={doc.key}
                  className={cn("doc-row", doc.state === "ready" && "is-ready")}
                  disabled={doc.state === "later"}
                  onClick={() => moves.open(m, doc.key)}
                >
                  <Icon name={DOC_MARK[doc.key]} size="s" className="text-ink-3" />
                  <span className="doc-name">{doc.name}</span>
                  <span className="doc-state">
                    {doc.state === "ready" && <Icon name="check" size="xs" />}
                    <span className={cn(doc.state === "drafting" && "text-work")}>{doc.label}</span>
                  </span>
                </button>
              );
            })}
          <div className="meeting-keys">
            {canJoin &&
              (inCall ? (
                <Chip>
                  <Icon name="headset" size="xs" />
                  In the call
                </Chip>
              ) : (
                <Button variant="primary" size="sm" onClick={() => moves.join(m)}>
                  <Icon name="headset" size="xs" />
                  Join
                </Button>
              ))}
            <Button size="sm" onClick={() => moves.open(m)}>
              Open the meeting <Icon name="right" size="xs" />
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
