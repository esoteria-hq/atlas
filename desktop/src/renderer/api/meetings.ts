// The rep's meetings (old Atlas apps/desktop/src/renderer/lib/today-meetings.ts `TodayMeeting` and
// views/atlas/CalendarData.ts): each event on their calendar in a window of time, who is on it,
// its link, what it is worth, and its three documents (the brief, the write-up, the transcript).
// A view model shaped like what the Calendar shows.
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

/** Busy times Find a time reads beside the rep's meetings: the rep's own across all their
 * calendars (null when none of them could say), each guest's by the address asked (null for one
 * whose calendar Atlas can't see), and `incomplete` when a calendar of the rep's couldn't answer,
 * each named in `problems`. */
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

export interface Meeting {
  transcriptOnly?: boolean;
  retainedChat?: boolean;
  offCalendar?: boolean;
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
  /** Only the rep's own team is on it. */
  internal?: boolean;
  /** The rep declined it: on their calendar, but their time stays free. */
  declined?: boolean;
  brief: MeetingDoc & {
    /** Why Atlas writes no brief for it (a hold, no one else on it, declined). */
    skip?: string | null;
  };
  writeUp?: MeetingDoc | null;
  transcript?: MeetingDoc | null;
  /** Why a recorded call has no write-up. */
  unwritten?: "failed" | "no_speech" | "no_words" | null;
}

export interface MeetingsRead {
  transcriptOnly?: boolean;
  retainedChat?: boolean;
  accounts?: CalendarAccount[];
  connection_id?: string | null;
  incomplete?: boolean;
  calendar_problem?: string | null;
  meetings: Meeting[];
  /** Whether the rep's calendar is connected; off, Atlas can't see their meetings. */
  calendar: "connected" | "off";
}

/** The meetings from `from` to `to` (ms); null when this Atlas can't read a calendar. */
export function useMeetings(from: number, to: number, enabled = true) {
  return useQuery({ ...meetingsQuery(useSources(), from, to), enabled });
}

/** Whether `from`–`to` lies in this month, the window whose meetings the engine follows
 * (pages.changed "calendar"): it looks at this month wherever the desktop is. */
function inThisMonth(from: number, to: number): boolean {
  const now = new Date();
  return (
    from >= new Date(now.getFullYear(), now.getMonth(), 1).getTime() &&
    to <= new Date(now.getFullYear(), now.getMonth() + 1, 1).getTime()
  );
}

/** The meetings in a window: this month's, or a day in it, followed; any other month read every
 * 30 seconds while it shows, as every window was before the engine followed the calendar. */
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
