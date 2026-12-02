// What Atlas noticed about a meeting, on its own page (old Atlas apps/desktop/src/renderer/views/
// atlas/CalendarData.ts `meetLine` with its record): the Calendar's line, said by the recording's
// times once there is one, and after a written-up call the first of the rep's commitments still
// open. A write-up tab that already says what was or wasn't recorded leaves the line to the time.
import type { MeetingRecord } from "../../api/meeting";
import type { Meeting } from "../../api/meetings";
import { commitmentState } from "./record-words";
import { endedSaid, isAllDay, isOver, meetingLine, type MeetingLine } from "../calendar";

/** A sentence to sit inside another: its first letter low, its end stop gone. */
const inSentence = (text: string) =>
  text.charAt(0).toLowerCase() + text.slice(1).replace(/[.!?]$/, "");

export function pageLine(
  scheduled: Meeting,
  now: number,
  live: boolean,
  page: { record: MeetingRecord | null; writeUpShown: boolean },
): MeetingLine {
  const { record } = page;
  // Called by the name the page's heading gives it: the recording's, once the user renamed it.
  const named = { ...scheduled, title: record?.title?.trim() || scheduled.title };
  const m = record?.turns.length
    ? {
        ...named,
        start: new Date(record.startedAt).toISOString(),
        end: new Date(record.endedAt).toISOString(),
        allDay: null,
      }
    : named;
  if (isAllDay(m) || !isOver(m, now) || m.writeUp?.state === "drafting")
    return meetingLine(m, now, live);
  // The engine writes a note for a silent recording, so its write-up reads as ready.
  if (record?.skipped === "no_speech")
    return { text: `${endedSaid(m, now, live)}. It was recorded, but nobody spoke.` };
  if (m.writeUp?.state === "ready") {
    const yours = record?.yours ?? [];
    const open = yours.find((c) => commitmentState(c, false) !== "done");
    if (open) {
      return {
        text: `Yours from this call: ${inSentence(open.task)}.`,
        act: { label: "What did I promise?", doc: "writeUp" },
      };
    }
    if (yours.length) return { text: "Everything owed from this call is done." };
    return meetingLine(m, now, live);
  }
  if (page.writeUpShown) return { text: `${endedSaid(m, now, live)}.` };
  return meetingLine(m, now, live);
}
