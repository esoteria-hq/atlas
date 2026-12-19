// The chosen day: its date and how far away it is, then its meetings, one open at a time.
import type { Ref } from "react";
import type { CalendarMeeting } from "../../api/meetings";
import type { Person } from "../../api/people";
import { Icon } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { listKey } from "../../components/long-list";
import { Chip } from "../../components/ui/chip";
import { cn } from "../../lib/utils";
import {
  awayWord,
  daysFrom,
  isOver,
  joinable,
  meetingName,
  monthName,
  timeOf,
} from "./calendar-words";
import { type DocKey, docsOf } from "./meeting-docs";
import { FewGuests, ManyGuests, useMe } from "./MeetingGuests";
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
  return (
    <div className={cn("meeting", open && "is-open", isOver(m, now) && "over")} {...listKey(m.id)}>
      <button
        type="button"
        className="meeting-head"
        aria-expanded={open}
        onClick={() => moves.toggle(m)}
      >
        <span data-content="" className="meeting-time tabular-nums">
          {timeOf(m)}
        </span>
        <span className="faces" aria-hidden="true">
          {faces.map((face, i) => (
            <i key={`${i}:${face}`}>{face}</i>
          ))}
        </span>
        <span data-content="" className="meeting-name">
          {m.flags?.offCalendar && <Icon name="mic" size="xs" className="mr-1 inline" />}
          {meetingName(m)}
        </span>
        <Icon name="down" size="xs" className="meeting-chev" />
      </button>
      {open && (
        <div className="meeting-docs">
          {m.flags?.offCalendar && (
            <p className="m-0 px-3 text-meta text-ink-3">Not on your calendar</p>
          )}
          <div className="px-3 text-meta empty:hidden">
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
                  className={cn("doc-row", doc.state === "ready" && "is-ready")}
                  disabled={doc.state === "later"}
                  onClick={() => moves.open(m, doc.key)}
                >
                  <span>{doc.name}</span>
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
                <Button variant="ghost" size="sm" onClick={() => moves.join(m)}>
                  <Icon name="headset" size="xs" />
                  Join
                </Button>
              ))}
            <span className="flex-1" />
            <Button size="sm" onClick={() => moves.open(m)}>
              Open the meeting <Icon name="right" size="xs" />
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
