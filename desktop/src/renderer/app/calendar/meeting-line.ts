// What Atlas noticed about one meeting (old Atlas apps/desktop/src/renderer/views/atlas/
// CalendarData.ts `meetLine`; old Atlas ADR-1854, ADR-1914): one sentence and its one move. Before
// the call, where its brief stands; after it, whether it was written up or why it wasn't. The
// meeting's own page says more (`pageLine`).
import { clockAt } from "../../../shared/clock-words";
import type { Meeting } from "../../api/meetings";
import { cap } from "../../lib/words";
import { endOf, isAllDay, isOver, meetingName, startOf, whenWord } from "./calendar-words";
import { type DocKey, LANDING_MS, outside } from "./meeting-docs";

export interface MeetingLine {
  text: string;
  /** Its one move: opening one of the meeting's documents. */
  act?: { label: string; doc: DocKey };
}

/** How an ended call is said, by its whole name: "Acme check-in yesterday". */
export const endedSaid = (m: Meeting, now: number, live: boolean) =>
  `${meetingName(m)} ${whenWord(m, now, live)}`;

/** `live`: the rep joined it from Atlas, so it is on now. */
export function meetingLine(m: Meeting, now: number, live: boolean): MeetingLine {
  const at = whenWord(m, now, live);
  const title = meetingName(m);
  if (m.transcriptOnly) {
    const text = `${title} ${at}.`;
    if (m.unwritten === "no_speech") return { text: `${text} It was recorded, but nobody spoke.` };
    if (m.transcript?.state === "ready")
      return {
        text: `${text} The transcript is ready.`,
        act: { label: "Read the transcript", doc: "transcript" },
      };
    if (m.transcript?.state === "drafting")
      return { text: `${text} Atlas is transcribing the recording.` };
    return { text };
  }
  if (isAllDay(m)) return { text: `${cap(at)}: ${title}.` };
  if (isOver(m, now)) return afterLine(m, now, endedSaid(m, now, live));
  const said = `${title} ${at}`;
  if (m.brief.state === "drafting") return { text: `Atlas is writing the brief for ${title}.` };
  if (m.brief.state === "ready") {
    return {
      text: `${said}. The brief is ready.`,
      act: { label: "What should I push for?", doc: "brief" },
    };
  }
  if (!outside(m)) return { text: `${said}. Just your team, nothing to prep.` };
  if (m.brief.skip) return { text: `${said}. No brief: ${m.brief.skip}.` };
  if (now >= startOf(m))
    return {
      text: `${said}. Atlas didn't write a brief for it before ${clockAt(startOf(m))}.`,
    };
  return {
    text: `${said}. Atlas writes the brief before the call.`,
  };
}

/** After the call: written up, being written, or why it wasn't. */
function afterLine(m: Meeting, now: number, said: string): MeetingLine {
  if (m.writeUp?.state === "drafting") {
    return { text: `${said}. Atlas is writing it up from the recording.` };
  }
  // Nobody spoke: the engine's write-up, when there is one, is only the note saying so.
  if (m.unwritten === "no_speech") return { text: `${said}. It was recorded, but nobody spoke.` };
  if (m.writeUp?.state === "ready") {
    return { text: `${said}. It's written up.` };
  }
  if (m.unwritten === "failed")
    return { text: `${said}. Atlas recorded it, but couldn't write it up.` };
  if (m.unwritten === "no_words") {
    return { text: `${said}. It was recorded, but Atlas couldn't make out any words.` };
  }
  return {
    text: `${said}. ${now - endOf(m) < LANDING_MS ? "Nothing recorded has landed yet." : "It wasn't recorded, so there is no write-up."}`,
  };
}
