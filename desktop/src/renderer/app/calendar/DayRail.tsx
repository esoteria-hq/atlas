// The chosen day (old Atlas apps/desktop/src/renderer/views/atlas/CalendarScreen.tsx `cday` and
// `DayRow`): its date and how far away it is, then its meetings, one open at a time, showing its
// brief, write-up and transcript, Join while the call is near, and Open the meeting. A meeting's
// faces are its first guests, never the user; open, a meeting with many gives them as one line.
import type { Ref } from "react";
import type { Meeting } from "../../api/meetings";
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
import { ManyGuests, useMe } from "./MeetingGuests";
import { guestsOf, type Me, shownAs, whoOf } from "./meeting-people";
import { SendLink } from "./SendLink";
import { initials } from "../rolodex";

export interface RailMoves {
  toggle: (m: Meeting) => void;
  join: (m: Meeting) => void;
  /** Opens the meeting's page, on one of its documents when one is named. */
  open: (m: Meeting, doc?: DocKey) => void;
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
  meetings: readonly Meeting[];
  /** The people the month's meetings name, read once by the page. */
  people: readonly Person[];
  open: Meeting | null;
  next: Meeting | null;
  /** Meetings the rep joined from Atlas, still on. */
  joined: ReadonlySet<string>;
  state: "reading" | "failed" | "ready";
  /** A calendar is connected: with none, an empty day is unknown, never "Nothing scheduled". */
  connected: boolean;
  moves: RailMoves;
  /** The rail itself, for the page to bring into view. */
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
        {/* R97: today is said by the grid's outlined day and the big date; the word stays for
            Tomorrow, Yesterday and the rest. */}
        {away !== 0 && <span className="chosen-away">{awayWord(away)}</span>}
      </div>
      {/* R97: a day with nothing in it is one plain line on the day column's edge, never a box
          saying nothing. */}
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
            meetings.map((m) => (
              <MeetingRow
                key={m.id}
                m={m}
                now={now}
                open={m.id === open?.id}
                canJoin={joinable(m, now, next)}
                inCall={joined.has(m.id)}
                moves={moves}
                faces={facesOf(m, people, me)}
                people={people}
              />
            ))
          )}
        </div>
      )}
    </aside>
  );
}

/** The initials of a meeting's first three guests, those the Rolodex has first; never the user. */
function facesOf(m: Meeting, people: readonly Person[], me: Me): string[] {
  const guests = guestsOf(whoOf(m.attendees, people, me));
  return [...guests.known, ...guests.others].slice(0, 3).map((w) => initials(shownAs(w).name));
}

/** One meeting: its time, who, its name and what it is worth; open, its documents and keys. */
function MeetingRow({
  m,
  now,
  open,
  canJoin,
  inCall,
  moves,
  faces,
  people,
}: {
  m: Meeting;
  now: number;
  open: boolean;
  canJoin: boolean;
  inCall: boolean;
  moves: RailMoves;
  /** Its first guests' initials. */
  faces: readonly string[];
  people: readonly Person[];
}) {
  return (
    // Keyed by the meeting, so Escape up from its page finds it again (Rule C.6, D-b5).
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
          {m.offCalendar && <Icon name="mic" size="xs" className="mr-1 inline" />}
          {meetingName(m)}
        </span>
        <Icon name="down" size="xs" className="meeting-chev" />
      </button>
      {open && (
        <div className="meeting-docs">
          {m.offCalendar && <p className="m-0 px-3 text-meta text-ink-3">Not on your calendar</p>}
          <div className="px-3 text-meta empty:hidden">
            <ManyGuests attendees={m.attendees} organizer={m.organizer} people={people} />
          </div>
          {/* Only papers that exist or are on their way; before the call no "after the call" rows. */}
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
            {m.joinUrl && !isOver(m, now) && <SendLink m={m} />}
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
