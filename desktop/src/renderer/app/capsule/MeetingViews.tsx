// A meeting's questions in the capsule: the offer to record (a card over the capsule, for a call
// that holds the microphone or a meeting about to start with when, where and who) and the
// two-hour check-in, asked in the capsule itself. Each runs a line out with the minute it waits,
// after which main settles it: an offer as Not now (a meeting's first reminder asked once more as
// it starts), a check-in by stopping the take.
import { useEffect, useState } from "react";
import type { CapsuleView, OfferedMeeting } from "../../../preload/bridge";
import { initials } from "../rolodex/people-words";
import { every } from "../../lib/timers";
import { TimeLeft } from "./sheet-parts";

type Offer = Extract<CapsuleView, { kind: "meeting-offer" }>;
type CheckIn = Extract<CapsuleView, { kind: "meeting-check-in" }>;

const answer = (yes: boolean) => window.atlas.capsule.act({ kind: "meeting-answer", yes });

/** The offer's card: a meeting about to start with its invite, else the call that holds the mic. */
export function MeetingOffer({ view }: { view: Offer }) {
  return (
    <div className="sheet" data-kind="meeting-offer">
      {view.scheduled && view.meeting ? (
        <StartingSoon title={view.title} meeting={view.meeting} />
      ) : (
        <div className="offer-head">
          <span className="offer-icon" aria-hidden="true">
            <svg viewBox="0 0 16 16">
              <rect x="5.5" y="1.8" width="5" height="8" rx="2.5" />
              <path d="M3.2 7.6a4.8 4.8 0 0 0 9.6 0M8 12.4v2" />
            </svg>
          </span>
          <span className="offer-words">
            <span className="offer-title">{view.title}</span>
            <span className="offer-about">
              Record audio? Atlas saves the transcript to the meeting.
            </span>
          </span>
        </div>
      )}
      {/* The card's grammar (P28): Not now first, the main key last, both inside the sheet; the
          red dot is the record glyph. Its minute runs out as the sheet's bottom hairline. */}
      <div className="offer-keys">
        <button type="button" className="sheet-key-words" onClick={() => answer(false)}>
          Not now
        </button>
        <button
          type="button"
          className="sheet-act offer-yes"
          data-main-key=""
          onClick={() => answer(true)}
        >
          <span className="rec-dot" aria-hidden="true" />
          {view.scheduled ? "Join & record" : "Record audio"}
        </button>
      </div>
      <TimeLeft key={view.closesAt} endsAt={view.closesAt} waitMs={view.waitMs} hairline />
    </div>
  );
}

function StartingSoon({ title, meeting }: { title: string; meeting: OfferedMeeting }) {
  const now = useNow();
  const start = Date.parse(meeting.start);
  const when = meetingTimes(start, Date.parse(meeting.end));
  return (
    <>
      <div className="offer-when">
        <span className="offer-soon">{startsIn(start, now)}</span>
        {meeting.briefReady && (
          <button
            type="button"
            className="offer-link"
            onClick={() => window.atlas.capsule.act({ kind: "meeting-brief" })}
          >
            Open brief
          </button>
        )}
      </div>
      <p className="offer-title">{title}</p>
      <p className="offer-facts">{[when, meeting.app].filter(Boolean).join(" · ")}</p>
      {meeting.people.length > 0 && (
        <div className="offer-people">
          <span className="offer-faces" aria-hidden="true">
            {meeting.people.slice(0, 2).map((name) => (
              <span key={name} className="offer-face">
                {initials(name)}
              </span>
            ))}
            {meeting.people.length > 2 && (
              <span className="offer-face">+{meeting.people.length - 2}</span>
            )}
          </span>
          <span className="offer-facts">{whoWords(meeting.people)}</span>
        </div>
      )}
    </>
  );
}

/** "Still in the meeting?" in the capsule itself: the take's clock, Keep and Stop, and its line. */
export function MeetingCheckIn({ view }: { view: CheckIn }) {
  const now = useNow();
  return (
    <>
      <span className="check-in-dot" aria-hidden="true" />
      <span className="check-in-clock">{clockOf(now - view.startedAt)}</span>
      <span className="check-in-ask">Still in the meeting?</span>
      {/* The bar's own keys (P35): Stop quiet first, Keep last as the main key. */}
      <span className="check-in-keys">
        <button
          type="button"
          className="capsule-key"
          aria-label="Stop recording"
          onClick={() => window.atlas.capsule.act({ kind: "meeting-stop" })}
        >
          Stop
        </button>
        <button
          type="button"
          className="capsule-key"
          data-main-key=""
          aria-label="Keep recording"
          onClick={() => window.atlas.capsule.act({ kind: "meeting-keep" })}
        >
          Keep
        </button>
      </span>
      <TimeLeft key={view.stopsAt} endsAt={view.stopsAt} waitMs={view.waitMs} bar />
    </>
  );
}

/** "4:03 to 4:33 PM": the word "to", never a dash, and one meridiem when both times share it
 * (P28). */
export function meetingTimes(start: number, end: number): string {
  const time = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit" });
  const parts = (at: number) => time.formatToParts(at);
  const period = (at: number) => parts(at).find((part) => part.type === "dayPeriod")?.value;
  const shared = period(start) !== undefined && period(start) === period(end);
  const first = shared
    ? parts(start)
        .filter((part) => part.type !== "dayPeriod")
        .map((part) => part.value)
        .join("")
        .trim()
    : time.format(start);
  return `${first} to ${time.format(end)}`;
}

/** The clock, a second at a time. */
function useNow(): number {
  const [now, setNow] = useState(Date.now);
  useEffect(() => every(1_000, () => setNow(Date.now())), []);
  return now;
}

/** "Starts in 2 min", rounded up; "Starting now" once it has. */
function startsIn(start: number, now: number): string {
  const minutes = Math.ceil((start - now) / 60_000);
  return minutes > 0 ? `Starts in ${minutes} min` : "Starting now";
}

/** "2:00:14", or "4:09" under an hour. */
function clockOf(ms: number): string {
  const seconds = Math.max(0, Math.floor(ms / 1_000));
  const [h, m, s] = [Math.floor(seconds / 3_600), Math.floor(seconds / 60) % 60, seconds % 60];
  const two = (n: number) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${two(m)}:${two(s)}` : `${m}:${two(s)}`;
}

/** "Dana Ruiz", "Dana Ruiz and Mark Kim", "Dana Ruiz and 3 others". */
function whoWords(people: readonly string[]): string {
  const [first = "", second] = people;
  if (people.length === 1) return first;
  return people.length === 2
    ? `${first} and ${second}`
    : `${first} and ${people.length - 1} others`;
}
