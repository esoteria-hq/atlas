// What Atlas noticed about a meeting, on its own page.
import type { MeetingRecord } from "../../api/meeting";
import type { CalendarMeeting } from "../../api/meetings";
import { commitmentState } from "./record-words";
import { endedSaid, isAllDay, isOver, meetingLine, type MeetingLine, type Zone } from "../calendar";

const inSentence = (text: string) =>
  text.charAt(0).toLowerCase() + text.slice(1).replace(/[.!?]$/, "");

export function pageLine(
  scheduled: CalendarMeeting,
  now: number,
  live: boolean,
  page: { record: MeetingRecord | null; writeUpShown: boolean },
  zone: Zone,
): MeetingLine {
  const { record } = page;
  const named = { ...scheduled, title: record?.title?.trim() || scheduled.title };
  const m = record?.turns.length
    ? {
        ...named,
        start: new Date(record.startedAt).toISOString(),
        end: new Date(record.endedAt).toISOString(),
        allDay: null,
      }
    : named;
  if (isAllDay(m) || !isOver(m, now, zone) || m.recording?.writeUp?.state === "drafting")
    return meetingLine(m, now, live, zone);
  if (record?.writeUp?.skipped === "no_speech")
    return { text: `${endedSaid(m, now, live, zone)}. It was recorded, but nobody spoke.` };
  if (m.recording?.writeUp?.state === "ready") {
    const yours = record?.yours ?? [];
    const open = yours.find((c) => commitmentState(c, false) !== "done");
    if (open) {
      return {
        text: `Yours from this call: ${inSentence(open.task)}.`,
        act: { label: "What did I promise?", doc: "writeUp" },
      };
    }
    if (yours.length) return { text: "Everything owed from this call is done." };
    return meetingLine(m, now, live, zone);
  }
  if (page.writeUpShown) return { text: `${endedSaid(m, now, live, zone)}.` };
  return meetingLine(m, now, live, zone);
}
