// What Atlas noticed about one meeting: one sentence and its one move.
import type { CalendarMeeting } from "../../api/meetings";
import { cap } from "../../lib/words";
import { endOf, isAllDay, isOver, meetingName, startOf, whenWord } from "./calendar-words";
import { clockIn, type Zone } from "../../lib/day-clock";
import { type DocKey, LANDING_MS, outside } from "./meeting-docs";

export interface MeetingLine {
  text: string;
  act?: { label: string; doc: DocKey };
}

export const endedSaid = (m: CalendarMeeting, now: number, live: boolean, zone?: Zone) =>
  `${meetingName(m)} ${whenWord(m, now, live, zone)}`;

export function meetingLine(
  m: CalendarMeeting,
  now: number,
  live: boolean,
  zone?: Zone,
): MeetingLine {
  const at = whenWord(m, now, live, zone);
  const title = meetingName(m);
  if (m.flags?.transcriptOnly) {
    const text = `${title} ${at}.`;
    if (m.recording?.unwritten === "no_speech")
      return { text: `${text} It was recorded, but nobody spoke.` };
    if (m.recording?.transcript?.state === "ready")
      return {
        text: `${text} The transcript is ready.`,
        act: { label: "Read the transcript", doc: "transcript" },
      };
    if (m.recording?.transcript?.state === "drafting")
      return { text: `${text} Atlas is transcribing the recording.` };
    return { text };
  }
  if (isAllDay(m)) return { text: `${cap(at)}: ${title}.` };
  if (isOver(m, now, zone)) return afterLine(m, now, endedSaid(m, now, live, zone), zone);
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
  if (now >= startOf(m, zone))
    return {
      text: `${said}. Atlas didn't write a brief for it before ${clockIn(startOf(m, zone), zone)}.`,
    };
  return {
    text: `${said}. Atlas writes the brief before the call.`,
  };
}

function afterLine(m: CalendarMeeting, now: number, said: string, zone?: Zone): MeetingLine {
  const rec = m.recording;
  if (rec?.writeUp?.state === "drafting") {
    return { text: `${said}. Atlas is writing it up from the recording.` };
  }
  if (rec?.unwritten === "no_speech")
    return { text: `${said}. It was recorded, but nobody spoke.` };
  if (rec?.writeUp?.state === "ready") {
    return { text: `${said}. It's written up.` };
  }
  if (rec?.unwritten === "failed")
    return { text: `${said}. Atlas recorded it, but couldn't write it up.` };
  if (rec?.unwritten === "no_words") {
    return { text: `${said}. It was recorded, but Atlas couldn't make out any words.` };
  }
  return {
    text: `${said}. ${now - endOf(m, zone) < LANDING_MS ? "Nothing recorded has landed yet." : "It wasn't recorded, so there is no write-up."}`,
  };
}
