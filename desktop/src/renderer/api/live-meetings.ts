// The Calendar and meeting page read real invites, busy times, retained transcripts and chat over
// the engine, act on a write-up there (Tell Atlas, the rep's verdict, and a rewrite with its
// Undo), and draft the emails offering times and sending a call's link as cards there. The page
// asks it carries (live-page-asks.ts) answer on a meeting, a person and a document.
import { AlreadyDone, answerOf } from "../../shared/engine-client";
import type {
  Meeting as WireMeeting,
  Recording,
  CalendarCreateParams,
} from "../../contract/generated";
import type { EngineClient } from "./index";
import { livePageAsks } from "./live-page-asks";
import type { MeetingRecord } from "./meeting";
import type { Meeting } from "./meetings";
import type { Reads } from "./source-map";
import type { AtlasSources } from "./sources";
import { sleep } from "../lib/timers";

export function meetingRow(m: WireMeeting): Meeting {
  // All-day dates are calendar dates, never instants converted to this computer's zone.
  const day = (iso: string) => iso.slice(0, 10);
  return {
    id: m.id,
    title: m.title,
    offCalendar: m.off_calendar,
    start: m.start,
    end: m.end,
    attendees: m.attendees,
    organizer: m.organizer || null,
    joinUrl: m.join_url,
    transcriptOnly: !m.briefs_enabled,
    retainedChat: true,
    allDay: m.all_day ? { from: day(m.start), to: day(m.end) } : null,
    declined: m.declined,
    brief: {
      state: m.brief_state ?? "absent",
      documentId: m.brief_id,
      skip: m.declined ? "Declined" : "",
    },
    writeUp: { state: m.write_up_state ?? "absent", documentId: m.write_up_id },
    unwritten: m.unwritten ?? null,
    transcript: {
      state:
        m.transcript_state === "ready"
          ? "ready"
          : ["pending", "transcribing"].includes(m.transcript_state)
            ? "drafting"
            : "absent",
    },
  };
}
/** The recording as its page shows it: the write-up's parts once Atlas has read them, the rep's
 * promises with their place among the write-up's promises. */
function recordingRow(r: Recording): MeetingRecord {
  const parts = r.write_up;
  const promises = parts?.promises ?? [];
  return {
    id: r.id,
    title: r.title,
    startedAt: Date.parse(r.started_at),
    endedAt: Date.parse(r.ended_at),
    transcriptOnly: true,
    transcriptState: r.state,
    problem: r.problem,
    writing: r.state === "pending" || r.state === "transcribing",
    failed: r.state === "failed",
    skipped: r.skipped ?? null,
    endedBy: r.ended_by,
    captureLossMs: r.capture_loss_ms,
    stalledMs: r.stalled_ms,
    micSilent: r.mic_silent,
    speakerBleed: r.speaker_bleed,
    summary: parts?.summary ?? "",
    decisions: parts?.decisions ?? [],
    risks: parts?.risks ?? [],
    yours: promises
      .filter((p) => p.whose === "user")
      .map((p) => ({
        index: p.index,
        task: p.task,
        quote: p.quote,
        due: p.due,
        doer: p.doer,
        needs: p.needs,
        condition: p.condition,
        filed: p.filed ?? null,
      })),
    theirs: promises
      .filter((p) => p.whose === "theirs")
      .map((p) => ({ who: p.who, task: p.task, due: p.due, condition: p.condition })),
    unconfirmed: promises
      .filter((p) => p.whose === "unclear")
      .map((p) => ({ task: p.task, quote: p.quote, due: p.due, condition: p.condition })),
    unbacked: parts?.unbacked ?? [],
    rewritten: parts?.rewritten ?? false,
    verdict: parts?.verdict ?? null,
    moments: parts?.moments ?? [],
    read: !!parts,
    turns: r.turns?.map((t) => ({ atSec: t.at_sec, speaker: t.speaker, text: t.text })) ?? [],
  };
}
/** Guests one calendar.free_busy read takes (the engine's cap: what getSchedule answers at once). */
const GUESTS_AT_ONCE = 20;
const addressOf = (guest: string) => guest.trim().toLowerCase();
const isAddress = (guest: string) => /^[^\s@]+@[^\s@]+$/.test(guest.trim());

/** The meetings group as the engine serves it (source-map.ts). */
export function liveMeetingSources(engine: EngineClient): Reads<"meetings"> {
  return {
    ...calendarSources(engine),
    ...recordingSources(engine),
    ...livePageAsks(engine),
  };
}

type CalendarSources = Pick<
  AtlasSources,
  "meetings" | "freeTime" | "selectCalendar" | "createMeeting" | "offerTimes" | "sendLink"
>;

/** The rep's calendar: the meetings in a window, free time, and booking or offering a time. */
function calendarSources(engine: EngineClient): CalendarSources {
  return {
    meetings: async (from, to) => {
      const read = await engine.request("calendar.list", {
        start: new Date(from).toISOString(),
        end: new Date(to).toISOString(),
      });
      return {
        ...read,
        meetings: read.meetings.map(meetingRow),
        transcriptOnly: !read.meetings.some((m) => m.briefs_enabled),
      };
    },
    // A guest the engine isn't asked about (not an address, or past the cap) is one Atlas can't see.
    freeTime: async (attendees, from, to, account) => {
      const asked = [...new Set(attendees.filter(isAddress).map(addressOf))];
      const read = await engine.request("calendar.free_busy", {
        start: new Date(from).toISOString(),
        end: new Date(to).toISOString(),
        attendees: asked.slice(0, GUESTS_AT_ONCE),
        connection_id: account,
      });
      return {
        mine: read.mine,
        guests: Object.fromEntries(attendees.map((g) => [g, read.guests[addressOf(g)] ?? null])),
        problems: read.problems ?? [],
        incomplete: read.incomplete ?? false,
      };
    },
    selectCalendar: async (connectionId) => {
      await engine.once("calendar.select", { connection_id: connectionId });
    },
    createMeeting: async (params: CalendarCreateParams) =>
      (await engine.request("calendar.create", params)).meeting?.id ?? null,
    offerTimes: async (offer) => {
      await engine.once("calendar.offer", offer);
    },
    sendLink: async (meetingId, people) => {
      await engine.once("calendar.send_link", { meeting_id: meetingId, people: [...people] });
    },
  };
}

type RecordingSources = Pick<
  AtlasSources,
  | "meeting"
  | "renameMeeting"
  | "renameSpeaker"
  | "downloadTranscript"
  | "tellAtlas"
  | "rateWriteUp"
  | "rewriteWriteUp"
  | "undoRewrite"
  | "retryRecording"
  | "retryBrief"
  | "retryWriteUp"
>;

/** One meeting's page: its recording and transcript, its write-up and brief, each tried again. */
function recordingSources(engine: EngineClient): RecordingSources {
  return {
    meeting: async (id) => {
      const { meeting, recording } = await engine.request("meeting.get", { meeting_id: id });
      return meeting
        ? {
            meeting: meetingRow(meeting),
            location: meeting.location,
            agenda: meeting.agenda,
            record: recording ? recordingRow(recording) : null,
          }
        : null;
    },
    renameMeeting: async (recordingId, title) => {
      const renamed = await engine.once("recording.rename", {
        recording_id: recordingId,
        title,
      });
      return renamed instanceof AlreadyDone ? null : (renamed.meeting?.id ?? null);
    },
    renameSpeaker: async (recordingId, from, to) => {
      await engine.once("transcript.rename-speaker", {
        recording_id: recordingId,
        from_name: from,
        to_name: to,
      });
    },
    downloadTranscript: async (recordingId) => {
      const result = await engine.request("transcript.download", { recording_id: recordingId });
      if (
        !(await window.atlas.files.saveToDownloads(
          result.name,
          new TextEncoder().encode(result.text),
        ))
      )
        throw new Error("Atlas couldn't save the transcript to Downloads.");
    },
    tellAtlas: async (recordingId, index, answer) =>
      (
        await engine
          .once("write_up.tell", { recording_id: recordingId, index, answer })
          .then(answerOf)
      ).status,
    rateWriteUp: async (recordingId, verdict, note) => {
      await engine.once("write_up.rate", {
        recording_id: recordingId,
        verdict,
        ...(note ? { note } : {}),
      });
    },
    rewriteWriteUp: async (recordingId) => {
      const started = await engine
        .once("write_up.rewrite", { recording_id: recordingId })
        .then(answerOf);
      await rewriteLanded(engine, started.meeting_id, started.document_id);
    },
    undoRewrite: async (recordingId) => {
      await engine.once("write_up.undo_rewrite", { recording_id: recordingId });
    },
    retryRecording: async (recordingId) => {
      await engine.once("recording.retry", { recording_id: recordingId });
    },
    retryBrief: async (meetingId) => {
      await engine.once("brief.generate", { kind: "pre", meeting_id: meetingId });
    },
    retryWriteUp: async (recordingId) => {
      await engine.once("write_up.rewrite", { recording_id: recordingId });
    },
  };
}

/** How often a rewrite Atlas is writing is read again, and how long reading its parts may take
 * once its words landed. */
const REWRITE_RECHECK_MS = 1500;
const PARTS_RECHECKS = 20;

/** Waits until the rewrite is the meeting's write-up, read into parts (or its words alone, when
 * the parts don't come); throws when Atlas set it aside because it failed. */
async function rewriteLanded(
  engine: EngineClient,
  meetingId: string,
  documentId: string,
): Promise<void> {
  let partsChecks = 0;
  while (true) {
    const { meeting, recording } = await engine.request("meeting.get", { meeting_id: meetingId });
    const written = meeting?.write_up_id === documentId;
    if (written && recording?.write_up?.write_up_id === documentId) return;
    if (written && ++partsChecks > PARTS_RECHECKS) return;
    if (!written && meeting?.write_up_state !== "drafting")
      throw new Error("Atlas couldn't rewrite it.");
    await sleep(REWRITE_RECHECK_MS);
  }
}
