// A meeting shown as itself (FIX-SPEC-AREAS 4.2): its start time where a mark would be, its name as
// the Calendar names it, who is on it in the Calendar's own words, and `Brief ready` at the foot
// once Atlas's brief for it is a document. It opens the brief when ready, else the meeting. The
// shelf holds the user's meetings from now to the end of their day, not declined, in order; with
// the calendar off it is not drawn.
import type { Meeting } from "../../../api/meetings";
import {
  endOf,
  guestsOf,
  isAllDay,
  lineOf,
  meetingName,
  startOf,
  useJoin,
  whoOf,
} from "../../calendar";
import type { Person } from "../../../api/people";
import { clockOf } from "../../../lib/time";
import type { Me } from "../../calendar";
import { Button } from "../../../components/ui/button";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { BRIEF_READY, JOIN } from "./board-words";
import { initials } from "../../rolodex";
import { BoardTile, FaceFace, Monogram } from "./Tile";

/** The meetings left in the user's day from `now`, not declined, in order. */
export function meetingsToday(meetings: readonly Meeting[], now: number): Meeting[] {
  const night = new Date(now);
  night.setHours(24, 0, 0, 0);
  return meetings
    .filter((m) => !m.declined && !isAllDay(m) && endOf(m) > now && startOf(m) < night.getTime())
    .sort((a, b) => startOf(a) - startOf(b));
}

/** Who is on it, as the Calendar's guest line says them: "Dana Ortiz, Sam Lee and 2 others". */
export function guestWords(m: Meeting, people: readonly Person[], me: Me): string | null {
  const { named, others } = lineOf(guestsOf(whoOf(m.attendees, people, me)));
  if (named.length === 0) return null;
  return `${named.join(", ")}${others > 0 ? ` and ${others} ${others === 1 ? "other" : "others"}` : ""}`;
}

/** Up to three of its guests who have a Rolodex page, as the Calendar names them (V-R6): their
 * faces lead the tile's foot. */
export function guestFaces(m: Meeting, people: readonly Person[], me: Me): string[] {
  return guestsOf(whoOf(m.attendees, people, me))
    .known.slice(0, MOST_FACES)
    .map((w) => w.name);
}

/** The most attendees' faces a meeting tile shows. */
export const MOST_FACES = 3;

/** The brief's document, once it is one. */
export const briefOf = (m: Meeting): string | null =>
  m.brief.state === "ready" && m.brief.documentId ? m.brief.documentId : null;

/** How early the join key comes on the next meeting (A-R57). */
export const JOIN_SOON_MS = 15 * 60_000;

/** Whether `m` is joinable now (A-R57): it has a web link and is under way or starts within 15
 * minutes. Only the next meeting is asked. */
export function joinsNow(m: Meeting, now: number): boolean {
  const start = startOf(m);
  return (
    !!m.joinUrl && /^https?:\/\//i.test(m.joinUrl) && endOf(m) > now && start - now <= JOIN_SOON_MS
  );
}

export function MeetingTile({
  meeting,
  who,
  onOpen,
  joinable = false,
  now = 0,
  faces = [],
}: {
  meeting: Meeting;
  who: string | null;
  onOpen: () => void;
  /** The next meeting, joinable now: its one quiet key, which opens the user's own call. */
  joinable?: boolean;
  now?: number;
  /** Its guests with a Rolodex page, three at most (`guestFaces`). */
  faces?: readonly string[];
}) {
  // As the Calendar prints a time, with am or pm (E-5).
  const time = clockOf(startOf(meeting));
  const name = meetingName(meeting);
  const brief = briefOf(meeting);
  return (
    <BoardTile
      tile="meeting"
      face
      id={meeting.id}
      label={`${time}, ${name}`}
      description={[who, brief ? BRIEF_READY : null].filter(Boolean).join(", ")}
      onOpen={onOpen}
      {...(joinable ? { extra: <JoinKey meeting={meeting} now={now} /> } : {})}
    >
      {/* V-R26b: the time is the meeting's figure, 17 px medium and fixed, with no share bar (its own
          text box is marked so the tile is never at zero; nothing grows to fill), and the faces
          of guests with a Rolodex page, 28 px, stand beside it; who is on it and the brief are at
          the foot, so the title keeps its two lines (the end review). */}
      <FaceFace
        mark={
          // A small face's height even with no faces, so every time in a row sits level (9.3 H12).
          <span className="flex min-h-7 w-full items-center justify-between gap-2">
            <span
              data-tile-visual=""
              data-meeting-time=""
              className="text-title font-medium text-ink tabular-nums"
            >
              {time}
            </span>
            {faces.length > 0 && (
              <span data-meeting-faces="" className="flex flex-none gap-1">
                {faces.slice(0, MOST_FACES).map((face) => (
                  <Monogram key={face} letters={initials(face)} small />
                ))}
              </span>
            )}
          </span>
        }
        name={name}
        // In a span of its own, so a cut list of guests ends in the ellipsis (9.3 H13).
        footLeft={who ? <span className="truncate">{who}</span> : undefined}
        footRight={brief ? <span className="text-ink">{BRIEF_READY}</span> : undefined}
      />
    </BoardTile>
  );
}

/** The Calendar's `Join`, opening the user's own call as the Calendar does (`useJoin`). */
function JoinKey({ meeting, now }: { meeting: Meeting; now: number }) {
  const { join } = useJoin(now);
  return (
    <Button size="sm" variant="ghost" {...ROVING_ROW} data-join="" onClick={() => join(meeting)}>
      {JOIN}
    </Button>
  );
}
