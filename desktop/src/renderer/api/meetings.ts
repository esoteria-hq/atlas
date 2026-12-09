// The user's meetings, as the Calendar shows them (ported from old Atlas
// apps/desktop/src/renderer/lib/today-meetings.ts `TodayMeeting`).
import { queryOptions, useQuery } from "@tanstack/react-query";
import { followed } from "./followed-pages";
import { kept } from "./page-copy";
import { type AtlasSources, useSources } from "./sources";
import type { CalendarAccount, MeetingBriefState } from "../../contract/generated";

/** A stretch of time someone is taken, as a calendar's free/busy answers it. */
export interface Busy {
  start: string;
  end: string;
}

/** Busy times Find a time reads beside the user's meetings: their own across all their calendars
 * (null when none could say), each guest's by address (null where Atlas can't see it), and
 * `incomplete` when one of the user's calendars couldn't answer, named in `problems`. */
export interface FreeBusyRead {
  mine: Busy[] | null;
  guests: Record<string, readonly Busy[] | null>;
  problems: string[];
  incomplete: boolean;
}

/** Where one of a meeting's documents stands (failed: Atlas couldn't write it); a written one
 * opens in Documents by its id. */
export interface MeetingDoc {
  state: MeetingBriefState;
  documentId?: string | null;
}

/** Boolean classification flags for a calendar meeting. */
interface CalendarMeetingFlags {
  transcriptOnly?: boolean;
  retainedChat?: boolean;
  offCalendar?: boolean;
  /** Only the user's own team is on it. */
  internal?: boolean;
  /** The user declined it: on their calendar, but their time stays free. */
  declined?: boolean;
}

/** Recording, write-up, and transcript state for a calendar meeting. */
interface CalendarMeetingRecording {
  writeUp?: MeetingDoc | null;
  transcript?: MeetingDoc | null;
  /** Why a recorded call has no write-up. */
  unwritten?: "failed" | "no_speech" | "no_words" | null;
}

export interface CalendarMeeting {
  id: string;
  /** Empty when the event has no title: the page names it by who is on it. */
  title: string;
  /** ISO. */
  start: string;
  end: string;
  /** A whole-day event, by its dates (YYYY-MM-DD, `to` the day after its last). */
  allDay?: { from: string; to: string } | null;
  /** Who is on it, by name as the calendar lists them. */
  attendees: string[];
  /** Who organizes it, as the calendar names them (an address); absent when it names no one. */
  organizer?: string | null;
  joinUrl?: string | null;
  brief: MeetingDoc & {
    /** Why Atlas writes no brief for it (a hold, no one else on it, declined). */
    skip?: string | null;
  };
  flags?: CalendarMeetingFlags;
  recording?: CalendarMeetingRecording;
}

export interface MeetingsRead {
  transcriptOnly?: boolean;
  accounts?: CalendarAccount[];
  connection_id?: string | null;
  incomplete?: boolean;
  calendar_problem?: string | null;
  meetings: CalendarMeeting[];
  /** Whether the user's calendar is connected; off, Atlas can't see their meetings. */
  calendar: "connected" | "off";
}

/** The meetings from `from` to `to` (ms); null when this Atlas can't read a calendar. */
export function useMeetings(from: number, to: number, enabled = true) {
  return useQuery({ ...meetingsQuery(useSources(), from, to), enabled });
}

const REACH = 14 * 3_600_000;

/** Whether `from`–`to` lies in this month in any time zone, the window whose meetings the engine
 * follows (pages.changed "calendar", `_month_anywhere` in atlas/api/page_changes.py). */
function inThisMonth(from: number, to: number): boolean {
  const now = Date.now();
  const first = new Date(now - REACH);
  const last = new Date(now + REACH);
  return (
    from >= Date.UTC(first.getUTCFullYear(), first.getUTCMonth(), 1) - REACH &&
    to <= Date.UTC(last.getUTCFullYear(), last.getUTCMonth() + 1, 1) + REACH
  );
}

/** The meetings in a window: this month's, or a day in it, followed; any other month read every 30
 * seconds while it shows. */
export const meetingsQuery = (
  sources: Pick<AtlasSources, "meetings" | "createMeeting">,
  from: number,
  to: number,
) => {
  const every = sources.createMeeting ? 30_000 : false;
  return queryOptions({
    queryKey: ["meetings", from, to],
    queryFn: () => sources.meetings(from, to),
    ...(inThisMonth(from, to) ? followed("calendar", every) : { ...kept, refetchInterval: every }),
  });
};
