// The Calendar's Atlas line (old Atlas apps/desktop/src/renderer/views/atlas/CalendarScreen.tsx):
// on another month, what that month holds, with Back to today; on this one, today's next call and
// what is ready for it.
import type { UseQueryResult } from "@tanstack/react-query";
import type { Meeting, MeetingsRead } from "../../api/meetings";
import type { LineAct } from "../../components/page";
import { isAllDay, meetingName, monthName, startOf, whenWord } from "./calendar-words";
import type { DocKey } from "./meeting-docs";
import { meetingLine } from "./meeting-line";

type Read = UseQueryResult<MeetingsRead | null>;

export function calendarLine(page: {
  y: number;
  mo: number;
  today: Date;
  now: number;
  isThisMonth: boolean;
  /** The month on screen, and this month. */
  month: Read;
  thisMonth: Read;
  next: Meeting | null;
  joined: ReadonlySet<string>;
  /** Opens the meeting's page on one of its documents. */
  open: (m: Meeting, doc: DocKey) => void;
  toToday: () => void;
  /** Connectors, to connect a calendar. */
  toConnectors: () => void;
}): { text: string; acts: LineAct[]; ask?: string } {
  const { month, thisMonth, next, now } = page;
  if (!page.isThisMonth) return otherMonth(page);
  if (thisMonth.isPending) return { text: "Reading your calendar.", acts: [] };
  if (thisMonth.isError) {
    return {
      text: "Atlas couldn't read your calendar. Nothing was changed.",
      acts: [{ label: "Try again", run: () => void thisMonth.refetch() }],
    };
  }
  const read = thisMonth.data ?? month.data;
  if (!read) return { text: "This Atlas can't read a calendar yet.", acts: [] };
  if (read.calendar === "off" && read.meetings.length === 0) {
    return {
      text: "No calendar is connected, so Atlas can't see your meetings.",
      acts: [{ label: "Connect one", run: page.toConnectors }],
    };
  }
  // R97: nothing left today, the next meeting in the month already read is said instead, with its
  // one act; only when the read holds none, "Nothing else on today." (Engine ask 28 would carry it
  // across a month's end.)
  const ahead = next ?? laterThan(read.meetings, now);
  if (!ahead) return { text: "Nothing else on today.", acts: [] };
  const line = meetingLine(ahead, now, page.joined.has(ahead.id));
  const act = line.act;
  // R125 (D11): when the line names the next meeting and its brief is ready, the ask that follows
  // from it is the page's one printed invitation ("What should I push for?"), not a second key of
  // the same words.
  if (act?.doc === "brief") return { text: line.text, acts: [], ask: act.label };
  return {
    text: line.text,
    acts: act ? [{ label: act.label, run: () => page.open(ahead, act.doc) }] : [],
  };
}

/** The first timed meeting still to start after `now`, of those read. */
export function laterThan(meetings: readonly Meeting[], now: number): Meeting | null {
  return (
    meetings
      .filter((m) => !m.transcriptOnly && !isAllDay(m) && startOf(m) > now)
      .sort((a, b) => startOf(a) - startOf(b))[0] ?? null
  );
}

/** Another month: what it holds, said whole when it is one meeting. */
function otherMonth(page: Parameters<typeof calendarLine>[0]): { text: string; acts: LineAct[] } {
  const { month, y, mo, today, now } = page;
  const back: LineAct[] = [{ label: "Back to today", run: page.toToday }];
  if (month.isPending) return { text: "Reading your calendar.", acts: back };
  if (month.isError) {
    return {
      text: "Atlas couldn't read your calendar. Nothing was changed.",
      acts: [{ label: "Try again", run: () => void month.refetch() }, ...back],
    };
  }
  if (!month.data) return { text: "This Atlas can't read a calendar yet.", acts: back };
  const list = month.data.meetings;
  if (month.data.calendar === "off" && list.length === 0) {
    return {
      text: "No calendar is connected, so Atlas can't see your meetings.",
      acts: [{ label: "Connect one", run: page.toConnectors }, ...back],
    };
  }
  const one = list.length === 1 ? list[0] : undefined;
  const later = y > today.getFullYear() || (y === today.getFullYear() && mo > today.getMonth());
  const text = one
    ? `${meetingName(one)}, ${whenWord(one, now)}.`
    : list.length
      ? `${list.length} meetings in ${monthName(y, mo)}.`
      : `Nothing on your calendar in ${monthName(y, mo)}${later ? " yet" : ""}.`;
  return { text, acts: back };
}
