// A meeting shown as itself: its start time, name and guests; it opens the brief when ready.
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

/** Up to three guests with a Rolodex page, as the Calendar names them. */
export function guestFaces(m: Meeting, people: readonly Person[], me: Me): string[] {
  return guestsOf(whoOf(m.attendees, people, me))
    .known.slice(0, MOST_FACES)
    .map((w) => w.name);
}

export const MOST_FACES = 3;

export const briefOf = (m: Meeting): string | null =>
  m.brief.state === "ready" && m.brief.documentId ? m.brief.documentId : null;

export const JOIN_SOON_MS = 15 * 60_000;

/** Under way or starting within 15 minutes, with a web link; ask it of the next meeting only. */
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
  joinable?: boolean;
  now?: number;
  faces?: readonly string[];
}) {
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
      <FaceFace
        mark={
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

function JoinKey({ meeting, now }: { meeting: Meeting; now: number }) {
  const { join } = useJoin(now);
  return (
    <Button size="sm" variant="ghost" {...ROVING_ROW} data-join="" onClick={() => join(meeting)}>
      {JOIN}
    </Button>
  );
}
