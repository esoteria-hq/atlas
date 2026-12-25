// One meeting, as its own page shows it: its calendar row, the invite and its recording (ported
// from old
// Atlas apps/desktop/src/renderer/lib/api/meetings.ts `MeetingDetail`).
import { useQuery } from "@tanstack/react-query";
import { useMeetingsApi } from "./live-meetings";
import type { CalendarMeeting } from "./meetings";
import { kept } from "./page-copy";

/** Transcript-extracted metadata shared by promises in a write-up. */
interface PromiseDetail {
  /** Whom the promise names, when the write-up gives a person. */
  who?: string | null;
  /** The words it was said in. */
  quote?: string | null;
  /** When it is due, as the write-up says it. */
  due?: string | null;
  /** A condition or hedge it was said with ("if legal signs off"). */
  condition?: string | null;
}

/** One of the user's commitments from the call. */
export interface Commitment extends PromiseDetail {
  /** Its place among the write-up's commitments, which an answer about it names. */
  index: number;
  task: string;
  /** Atlas can do it when asked; the user does it; or the write-up names no one. */
  doer: "atlas" | "you" | null;
  /** What Atlas needs from the user before it can. */
  needs?: string | null;
  /**
   * Asked of Atlas, and where it stands: Atlas on it, waiting on the user, done once something of
   * it went out or was made, or failed.
   */
  filed?: "pending" | "waiting" | "done" | "failed" | null;
}

/** One turn of the transcript. */
export interface MeetingTranscriptTurn {
  /** Seconds from the start of the recording, when the line carries them. */
  atSec: number | null;
  speaker: string | null;
  text: string;
}

/** A shared-screen visual kept with the meeting's write-up. */
export interface WriteUpVisual {
  tag: string;
  atSec: number;
  caption: string;
  mediaType: "image/png" | "image/jpeg" | "image/webp";
  width: number;
  height: number;
}

/** A loaded shared-screen visual ready to render as an image. */
export interface MeetingVisualImage {
  tag: string;
  atSec: number;
  caption: string;
  mediaType: string;
  dataUrl: string;
  width: number;
  height: number;
}

/** What could still go wrong or stays open: raised in the meeting (its words), or Atlas's own
 * reading of the call. */
export interface Risk {
  text: string;
  basis: "said" | "inferred";
  quote?: string | null;
}

/** Transcript pipeline state for a recorded meeting. */
interface MeetingTranscriptMeta {
  only?: boolean;
  state?: "pending" | "transcribing" | "ready" | "failed";
  problem?: string | null;
}

/** Capture quality diagnostics from the recording device. */
interface MeetingCaptureHealth {
  /** How the take ended. */
  endedBy?: "schedule" | "quit" | "external" | null;
  lossMs?: number;
  stalledMs?: number;
  micSilent?: boolean;
  /** The mic heard the far end through the user's speakers: the page suggests headphones. */
  speakerBleed?: boolean;
}

/** Write-up generation status and coverage flags. */
interface MeetingWriteUpState {
  /** Still being written up. */
  writing?: boolean;
  /** Recorded, but no write-up came of it. */
  failed?: boolean;
  skipped?: "no_speech" | "no_words" | null;
  /** The write-up doesn't cover the whole transcript; or Atlas couldn't check it against it. */
  truncated?: boolean;
  unchecked?: boolean;
}

/** User review and structured parsing metadata for a write-up. */
interface MeetingWriteUpReview {
  /** Atlas rewrote it, and the earlier write-up can be put back. */
  rewritten?: boolean;
  /** The user's verdict on the write-up. */
  verdict?: "up" | "down" | null;
  /** Questions that find a moment in the transcript, Atlas's from its reading of the write-up. */
  moments?: string[];
  /** The write-up was read into its parts: false while it is not yet (or when its reading
   * failed), when the page shows the write-up's words alone. */
  read?: boolean;
}

/** Calendar event linkage for a recording. */
interface MeetingCalendarLink {
  /** Another recording of the same meeting, by its name; the calendar shows the longer one. */
  alsoOf?: string | null;
  /** The calendar event it was recorded for is gone. */
  gone?: boolean;
}

export interface MeetingRecord {
  id: string;
  /** Its own name, once the user renamed it. */
  title: string | null;
  /** When the recording started and ended (ms). */
  startedAt: number;
  endedAt: number;
  /** Markdown. */
  summary: string;
  decisions: string[];
  risks: Risk[];
  /** The user's own commitments. */
  yours: Commitment[];
  /** Commitments the write-up couldn't confirm anyone owes. */
  unconfirmed: (PromiseDetail & { task: string })[];
  /** What the other side owes the user. */
  theirs: (PromiseDetail & { who: string; task: string })[];
  /** Lines Atlas took out because the transcript doesn't back them, by write-up section. */
  unbacked: { section: string; line: string }[];
  /** Shared-screen visuals kept with the write-up, in timestamp order. */
  visuals: WriteUpVisual[];
  turns: MeetingTranscriptTurn[];
  transcript?: MeetingTranscriptMeta;
  capture?: MeetingCaptureHealth;
  writeUp?: MeetingWriteUpState;
  review?: MeetingWriteUpReview;
  calendar?: MeetingCalendarLink;
}

export interface MeetingView {
  meeting: CalendarMeeting;
  /** Where it happens, and the organizer's own words, from the invite. */
  location?: string | null;
  agenda?: string | null;
  record: MeetingRecord | null;
}

export const RECHECK_MS = 30_000;

/** One meeting; null when Atlas can't find it on the calendars it reads. Read again only while
 * `landing` says what was recorded is still arriving; a failed read waits for Try again. Kept in
 * the page copy, so after a relaunch its page shows the meeting at once rather than "Reading your
 * calendar." for a round trip. */
export function useMeeting(id: string, landing: (view: MeetingView) => boolean = () => false) {
  const meetings = useMeetingsApi();
  return useQuery({
    queryKey: ["meeting", id],
    queryFn: () => meetings.meeting(id),
    ...kept,
    staleTime: 0,
    refetchInterval: ({ state }) =>
      state.status !== "error" && state.data && landing(state.data) ? RECHECK_MS : false,
  });
}
