// One meeting, as its own page shows it (old Atlas apps/desktop/src/renderer/lib/api/meetings.ts
// `MeetingDetail` and views/atlas/MeetingScreen.tsx): its calendar row, what the invite says, and
// its recording once there is one: the write-up with the rep's commitments, what the other side
// owes, and the transcript's turns. View models shaped like what the Meeting page shows.
import { useQuery } from "@tanstack/react-query";
import type { Meeting } from "./meetings";
import { kept } from "./page-copy";
import { useSources } from "./sources";

/** One of the rep's commitments from the call. */
export interface Commitment {
  /** Its place among the write-up's commitments, which an answer about it names. */
  index: number;
  task: string;
  /** The words it was said in. */
  quote?: string | null;
  /** When it is due, as the write-up says it. */
  due?: string | null;
  /** Atlas can do it when asked; the rep does it; or the write-up names no one. */
  doer: "atlas" | "you" | null;
  /** What Atlas needs from the rep before it can. */
  needs?: string | null;
  /** A condition or hedge it was said with ("if legal signs off"). */
  condition?: string | null;
  /** Asked of Atlas, and where it stands: Atlas on it, waiting on the rep (a card or a question
   * in its chat), done once something of it went out or was made, or failed. */
  filed?: "pending" | "waiting" | "done" | "failed" | null;
}

/** One turn of the transcript. */
export interface Turn {
  /** Seconds from the start of the recording, when the line carries them. */
  atSec: number | null;
  speaker: string | null;
  text: string;
}

/** What could still go wrong or stays open: raised in the meeting (its words), or Atlas's own
 * reading of the call. */
export interface Risk {
  text: string;
  basis: "said" | "inferred";
  quote?: string | null;
}

export interface MeetingRecord {
  transcriptOnly?: boolean;
  transcriptState?: "pending" | "transcribing" | "ready" | "failed";
  problem?: string | null;
  id: string;
  /** Its own name, once the rep renamed it. */
  title: string | null;
  /** When the recording started and ended (ms). */
  startedAt: number;
  endedAt: number;
  /** Still being written up. */
  writing?: boolean;
  /** Recorded, but no write-up came of it. */
  failed?: boolean;
  skipped?: "no_speech" | "no_words" | null;
  /** The holes in the take: how it ended, audio lost or stalled (ms), the rep's mic silent. */
  endedBy?: "schedule" | "quit" | "external" | null;
  captureLossMs?: number;
  stalledMs?: number;
  micSilent?: boolean;
  /** The mic heard the far end through the user's speakers: the page suggests headphones. */
  speakerBleed?: boolean;
  /** The write-up doesn't cover the whole transcript; or Atlas couldn't check it against it. */
  truncated?: boolean;
  unchecked?: boolean;
  /** Markdown. */
  summary: string;
  decisions: string[];
  risks: Risk[];
  /** The rep's own commitments. */
  yours: Commitment[];
  /** Commitments the write-up couldn't confirm anyone owes. */
  unconfirmed: {
    task: string;
    quote?: string | null;
    due?: string | null;
    condition?: string | null;
  }[];
  /** What the other side owes the rep. */
  theirs: { who: string; task: string; due?: string | null; condition?: string | null }[];
  /** Lines Atlas took out because the transcript doesn't back them, by write-up section. */
  unbacked: { section: string; line: string }[];
  /** Atlas rewrote it, and the earlier write-up can be put back. */
  rewritten?: boolean;
  /** The rep's verdict on the write-up. */
  verdict?: "up" | "down" | null;
  /** Questions that find a moment in the transcript, Atlas's from its reading of the write-up. */
  moments?: string[];
  /** The write-up was read into its parts: false while it is not yet (or when its reading
   * failed), when the page shows the write-up's words alone. */
  read?: boolean;
  turns: Turn[];
  /** Another recording of the same meeting, by its name; the calendar shows the longer one. */
  alsoOf?: string | null;
  /** The calendar event it was recorded for is gone. */
  calendarGone?: boolean;
}

export interface MeetingView {
  meeting: Meeting;
  /** Where it happens, and the organizer's own words, from the invite. */
  location?: string | null;
  agenda?: string | null;
  record: MeetingRecord | null;
}

/** How often a meeting still landing is read again (old Atlas `RECORD_RECHECK_MS`). */
export const RECHECK_MS = 30_000;

/** One meeting; null when Atlas can't find it on the calendars it reads. Read again while
 * `landing` says Atlas is still on it, and after a read of it fails (old Atlas ADR-1854). Kept
 * (ESO-484): after a relaunch its page said "Reading your calendar." for one round trip. */
export function useMeeting(id: string, landing: (view: MeetingView) => boolean = () => false) {
  const sources = useSources();
  return useQuery({
    queryKey: ["meeting", id],
    queryFn: () => sources.meeting(id),
    // Nothing reads it ahead, and what the user changed on the page (a verdict) is read again on
    // the next visit, however soon.
    ...kept,
    staleTime: 0,
    refetchInterval: ({ state }) =>
      sources.createMeeting || (state.data && (state.status === "error" || landing(state.data)))
        ? RECHECK_MS
        : false,
  });
}
