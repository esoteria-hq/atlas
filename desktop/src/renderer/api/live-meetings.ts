// The Calendar and meeting page's sources the engine serves: invites, busy times, transcripts and
// write-ups.
import { AlreadyDone, answerOf, type EngineClient } from "../../shared/engine-client";
import type {
  Meeting as WireMeeting,
  Recording,
  CalendarCreateParams,
} from "../../contract/generated";
import { defineEngineApi, useEngineApi } from "./engine-api";
import type { MeetingRecord } from "./meeting";
import type { CalendarMeeting, MeetingsApi, RecordingActionsApi } from "./meetings";
import { sleep } from "../lib/timers";

export function meetingRow(m: WireMeeting): CalendarMeeting {
  // All-day dates are calendar dates, never instants converted to this computer's zone.
  const day = (iso: string) => iso.slice(0, 10);
  return {
    id: m.id,
    title: m.title,
    start: m.start,
    end: m.end,
    attendees: m.attendees,
    organizer: m.organizer || null,
    ...(m.join_url !== undefined ? { joinUrl: m.join_url } : {}),
    allDay: m.all_day ? { from: day(m.start), to: day(m.end) } : null,
    brief: {
      state: m.brief_state ?? "absent",
      ...(m.brief_id !== undefined ? { documentId: m.brief_id } : {}),
      skip: m.declined ? "Declined" : "",
    },
    flags: {
      ...(m.off_calendar !== undefined ? { offCalendar: m.off_calendar } : {}),
      transcriptOnly: !m.briefs_enabled,
      retainedChat: true,
      ...(m.declined !== undefined ? { declined: m.declined } : {}),
    },
    recording: {
      writeUp: {
        state: m.write_up_state ?? "absent",
        ...(m.write_up_id !== undefined ? { documentId: m.write_up_id } : {}),
      },
      unwritten: m.unwritten ?? null,
      transcript: {
        state:
          m.transcript_state === "ready"
            ? "ready"
            : ["pending", "transcribing"].includes(m.transcript_state)
              ? "drafting"
              : "absent",
      },
    },
  };
}
function recordingRow(r: Recording): MeetingRecord {
  const parts = r.write_up;
  const promises = parts?.promises ?? [];
  return {
    id: r.id,
    title: r.title,
    startedAt: Date.parse(r.started_at),
    endedAt: Date.parse(r.ended_at),
    transcript: {
      only: true,
      state: r.state,
      ...(r.problem !== undefined ? { problem: r.problem } : {}),
    },
    writeUp: {
      writing: r.state === "pending" || r.state === "transcribing",
      failed: r.state === "failed",
      skipped: r.skipped ?? null,
    },
    capture: {
      ...(r.ended_by !== undefined ? { endedBy: r.ended_by } : {}),
      ...(r.capture_loss_ms !== undefined ? { lossMs: r.capture_loss_ms } : {}),
      ...(r.stalled_ms !== undefined ? { stalledMs: r.stalled_ms } : {}),
      ...(r.mic_silent !== undefined ? { micSilent: r.mic_silent } : {}),
      ...(r.speaker_bleed !== undefined ? { speakerBleed: r.speaker_bleed } : {}),
    },
    summary: parts?.summary ?? "",
    decisions: parts?.decisions ?? [],
    risks: parts?.risks ?? [],
    yours: promises
      .filter((p) => p.whose === "user")
      .map((p) => ({
        index: p.index,
        who: p.who || null,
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
      .map((p) => ({
        who: p.who,
        task: p.task,
        quote: p.quote || null,
        due: p.due,
        condition: p.condition,
      })),
    unconfirmed: promises
      .filter((p) => p.whose === "unclear")
      .map((p) => ({ task: p.task, quote: p.quote, due: p.due, condition: p.condition })),
    unbacked: parts?.unbacked ?? [],
    visuals:
      parts?.visuals?.map((v) => ({
        tag: v.tag,
        atSec: v.at_sec,
        caption: v.caption,
        mediaType: v.media_type,
        width: v.width ?? 0,
        height: v.height ?? 0,
      })) ?? [],
    review: {
      rewritten: parts?.rewritten ?? false,
      verdict: parts?.verdict ?? null,
      moments: parts?.moments ?? [],
      read: !!parts,
    },
    turns: r.turns?.map((t) => ({ atSec: t.at_sec, speaker: t.speaker, text: t.text })) ?? [],
  };
}
/** Guests one calendar.free_busy read takes (the engine's cap: what getSchedule answers at once). */
const GUESTS_AT_ONCE = 20;
const addressOf = (guest: string) => guest.trim().toLowerCase();
const isAddress = (guest: string) => /^[^\s@]+@[^\s@]+$/.test(guest.trim());

type MeetingSources = MeetingsApi & RecordingActionsApi;

export function liveMeetingSources(engine: EngineClient): MeetingSources {
  return {
    ...calendarSources(engine),
    ...meetingRecordSources(engine),
    ...recordingActionSources(engine),
  };
}

export const meetingsApi = defineEngineApi<MeetingsApi>("meetings", (engine) => ({
  ...calendarSources(engine),
  ...meetingRecordSources(engine),
}));

export function useMeetingsApi(): MeetingsApi {
  return useEngineApi(meetingsApi);
}

export const recordingActionsApi = defineEngineApi<RecordingActionsApi>(
  "recording-actions",
  recordingActionSources,
);

export function useRecordingActionsApi(): RecordingActionsApi {
  return useEngineApi(recordingActionsApi);
}

type CalendarSources = Pick<
  MeetingsApi,
  "meetings" | "freeTime" | "selectCalendar" | "createMeeting" | "offerTimes" | "sendLink"
>;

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
    freeTime: async (attendees, from, to, account) => {
      const asked = [...new Set(attendees.filter(isAddress).map(addressOf))];
      const read = await engine.request("calendar.free_busy", {
        start: new Date(from).toISOString(),
        end: new Date(to).toISOString(),
        attendees: asked.slice(0, GUESTS_AT_ONCE),
        ...(account !== undefined ? { connection_id: account } : {}),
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

type MeetingRecordSources = Pick<
  MeetingsApi,
  | "meeting"
  | "renameMeeting"
  | "renameSpeaker"
  | "tellAtlas"
  | "rateWriteUp"
  | "rewriteWriteUp"
  | "undoRewrite"
  | "recordingVisual"
>;

function meetingRecordSources(engine: EngineClient): MeetingRecordSources {
  return {
    meeting: async (id) => {
      const { meeting, recording } = await engine.request("meeting.get", { meeting_id: id });
      return meeting
        ? {
            meeting: meetingRow(meeting),
            ...(meeting.location !== undefined ? { location: meeting.location } : {}),
            ...(meeting.agenda !== undefined ? { agenda: meeting.agenda } : {}),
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
    recordingVisual: async (recordingId, tag) => {
      const res = await engine.request("recording.visual", { recording_id: recordingId, tag });
      return {
        tag: res.tag,
        atSec: res.at_sec,
        caption: res.caption,
        mediaType: res.media_type,
        dataUrl: `data:${res.media_type};base64,${res.data}`,
        width: res.width ?? 0,
        height: res.height ?? 0,
      };
    },
  };
}

function recordingActionSources(engine: EngineClient): RecordingActionsApi {
  return {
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

const REWRITE_RECHECK_MS = 1500;
const PARTS_RECHECKS = 20;
const MAX_REWRITE_CHECKS = 120;

export async function rewriteLanded(
  engine: EngineClient,
  meetingId: string,
  documentId: string,
  signal?: AbortSignal,
): Promise<void> {
  let partsChecks = 0;
  for (let check = 0; check < MAX_REWRITE_CHECKS; check += 1) {
    if (signal?.aborted) throw new Error("Rewrite polling aborted.");
    const { meeting, recording } = await engine.request("meeting.get", { meeting_id: meetingId });
    if (signal?.aborted) throw new Error("Rewrite polling aborted.");
    const written = meeting?.write_up_id === documentId;
    if (written && recording?.write_up?.write_up_id === documentId) return;
    if (written && ++partsChecks > PARTS_RECHECKS) return;
    if (!written && meeting?.write_up_state !== "drafting")
      throw new Error("Atlas couldn't rewrite it.");
    await sleep(REWRITE_RECHECK_MS);
  }
  throw new Error("Atlas is still rewriting this; check back in a moment.");
}
