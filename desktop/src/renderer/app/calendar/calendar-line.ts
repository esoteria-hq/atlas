// The Calendar's Atlas line: what another month holds, or today's next call and what's ready.
import type { UseQueryResult } from "@tanstack/react-query";
import type { CalendarMeeting, MeetingsRead } from "../../api/meetings";
import type { LineAct } from "../../components/page";
import { isAllDay, meetingName, monthName, startOf, whenWord } from "./calendar-words";
import type { Zone } from "../../lib/day-clock";
import type { DocKey } from "./meeting-docs";
import { meetingLine } from "./meeting-line";

type Read = UseQueryResult<MeetingsRead | null>;

export function calendarLine(page: {
  y: number;
  mo: number;
  today: Date;
  now: number;
  isThisMonth: boolean;
  month: Read;
  thisMonth: Read;
  next: CalendarMeeting | null;
  joined: ReadonlySet<string>;
  open: (m: CalendarMeeting, doc: DocKey) => void;
  toToday: () => void;
  toConnectors: () => void;
  zone: Zone;
}): { text: string; acts: LineAct[]; ask?: string } {
  const { month, thisMonth, next, now, zone } = page;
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
  const ahead = next ?? laterThan(read.meetings, now, zone);
  if (!ahead) return { text: "Nothing else on today.", acts: [] };
  const line = meetingLine(ahead, now, page.joined.has(ahead.id), zone);
  const act = line.act;
  if (act?.doc === "brief") return { text: line.text, acts: [], ask: act.label };
  return {
    text: line.text,
    acts: act ? [{ label: act.label, run: () => page.open(ahead, act.doc) }] : [],
  };
}

export function laterThan(
  meetings: readonly CalendarMeeting[],
  now: number,
  zone: Zone,
): CalendarMeeting | null {
  return (
    meetings
      .filter((m) => !m.flags?.transcriptOnly && !isAllDay(m) && startOf(m, zone) > now)
      .sort((a, b) => startOf(a, zone) - startOf(b, zone))[0] ?? null
  );
}

function otherMonth(page: Parameters<typeof calendarLine>[0]): { text: string; acts: LineAct[] } {
  const { month, y, mo, today, now, zone } = page;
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
    ? `${meetingName(one)}, ${whenWord(one, now, false, zone)}.`
    : list.length
      ? `${list.length} meetings in ${monthName(y, mo)}.`
      : `Nothing in ${monthName(y, mo)}${later ? " yet" : ""}.`;
  return { text, acts: back };
}
