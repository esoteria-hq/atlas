// The preview's page sources: what the engine serves asked of the fake engine (the Rolodex,
// connectors, chat, the month's tally as world.ts sets it), with the samples' meetings, routines
// and documents too (samples/sample.ts), and what the samples leave out filled in so every control
// has something to do: Find a time's guests, New meeting, offering times and sending a call's link
// (drafted as cards by the fake engine) and the calendar accounts (the fake engine's), and every
// waiting card's worth.
// A meeting the fake engine recorded (world-meetings.ts) is read and acted on through it, and a
// file it published (in a chat) is read from it.
import { backsApi } from "../src/renderer/api/backs";
import { chatApi } from "../src/renderer/api/chat-engine";
import { accountApi, engineRep } from "../src/renderer/api/engine-account";
import { documentsApi } from "../src/renderer/api/engine-documents";
import { routinesApi } from "../src/renderer/api/engine-routines";
import {
  liveMeetingSources,
  meetingsApi,
  recordingActionsApi,
} from "../src/renderer/api/live-meetings";
import type { Busy, FreeBusyRead } from "../src/renderer/api/meetings";
import { remindersApi } from "../src/renderer/api/person";
import { filesApi, publishedFileSources } from "../src/renderer/api/published-files";
import type { EngineClient } from "../src/shared/engine-client";
import type { FakeEngine } from "../tests/renderer/fake-engine";
import { EMPTY } from "./samples/empty";
import { SAMPLES } from "./samples/sample";

const at = (days: number, hour: number, minutes = 0) => {
  const day = new Date();
  day.setDate(day.getDate() + days);
  day.setHours(hour, minutes, 0, 0);
  return day.toISOString();
};

/** What calendar.free_busy would read: the rep's team calendar busy tomorrow afternoon, and each
 * guest's busy times this week and next; Marcus's calendar (at Globex) Atlas can't see. */
function freeBusy(guests: readonly string[]): FreeBusyRead {
  const busy = (shift: number): Busy[] =>
    [0, 1, 2, 3, 4, 7, 8, 9].map((day) => ({
      start: at(day, 9 + ((day + shift) % 4), 0),
      end: at(day, 10 + ((day + shift) % 4), 30),
    }));
  return {
    mine: [{ start: at(1, 15), end: at(1, 16) }],
    guests: Object.fromEntries(
      guests.map((guest, i) => [guest, guest.endsWith("@globex.com") ? null : busy(i)]),
    ),
    problems: [],
    incomplete: false,
  };
}

/** The sample meetings, with what they leave out: a meeting the user makes (and the calendar
 * accounts) is the engine's. */
function configureMeetings(client: EngineClient, engine: FakeEngine): void {
  const live = liveMeetingSources(client);
  const sample = SAMPLES.meetings;
  const engineRecording = (id: string) =>
    [...engine.calendar.records.values()].some((record) => record.id === id);
  meetingsApi.replace(client, {
    ...sample,
    meetings: async (from, to) => {
      const [ours, made] = await Promise.all([sample.meetings(from, to), live.meetings(from, to)]);
      return {
        ...made,
        calendar: "connected",
        meetings: [...(ours?.meetings ?? []), ...(made?.meetings ?? [])],
      };
    },
    meeting: async (id) => (await sample.meeting(id)) ?? live.meeting(id),
    ...(live.createMeeting !== undefined ? { createMeeting: live.createMeeting } : {}),
    ...(live.offerTimes !== undefined ? { offerTimes: live.offerTimes } : {}),
    ...(live.sendLink !== undefined ? { sendLink: live.sendLink } : {}),
    ...(live.selectCalendar !== undefined ? { selectCalendar: live.selectCalendar } : {}),
    ...(live.recordingVisual !== undefined ? { recordingVisual: live.recordingVisual } : {}),
    freeTime: async (guests) => freeBusy(guests),
    // A write-up the engine wrote (world-meetings.ts) is acted on through the engine; a sample's,
    // through the samples.
    tellAtlas: async (id, index, answer) =>
      (engineRecording(id) ? live.tellAtlas : sample.tellAtlas)?.(id, index, answer) ?? "busy",
    rateWriteUp: (id, verdict, note) =>
      (engineRecording(id) ? live : sample).rateWriteUp(id, verdict, note),
    renameSpeaker: (id, from, to) =>
      (engineRecording(id) ? live : sample).renameSpeaker(id, from, to),
    rewriteWriteUp: (id) => (engineRecording(id) ? live : sample).rewriteWriteUp(id),
    undoRewrite: (id) => (engineRecording(id) ? live : sample).undoRewrite(id),
  });
  recordingActionsApi.replace(client, {
    ...(live.downloadTranscript !== undefined
      ? { downloadTranscript: live.downloadTranscript }
      : {}),
    ...(live.retryRecording !== undefined ? { retryRecording: live.retryRecording } : {}),
  });
  chatApi.override(client, { ...SAMPLES.pageAsks, pageAsks: undefined });
}

/** Configures everything the main window reads in the preview. */
export function previewSources(client: EngineClient, engine: FakeEngine): void {
  const published = publishedFileSources(client);
  // A file Atlas published in a chat is the engine's; any other (What Atlas did's, Documents')
  // is a sample.
  const either =
    <T>(engines: (id: string) => Promise<T>, ours: (id: string) => Promise<T>) =>
    (id: string) =>
      engine.publishedFiles.has(id) ? engines(id) : ours(id);
  backsApi.replace(client, { proactivity: true });
  accountApi.replace(client, { ...engineRep(client), ...SAMPLES.account });
  filesApi.replace(client, {
    ...SAMPLES.files,
    sessionFiles: published.sessionFiles,
    file: either(published.file, SAMPLES.files.file),
    fileBytes: either(published.fileBytes, SAMPLES.files.fileBytes),
    fileText: either(published.fileText, SAMPLES.files.fileText),
    fileSheets: either(published.fileSheets, SAMPLES.files.fileSheets),
    filePdf: either(published.filePdf, SAMPLES.files.filePdf),
  });
  configureMeetings(client, engine);
  routinesApi.replace(client, {
    ...SAMPLES.routines,
    // The samples' suggestions, then the world's own findings (world.ts).
    routineSuggestions: async () => [
      ...(await SAMPLES.routines.routineSuggestions()),
      ...engine.work.suggestions,
    ],
  });
  documentsApi.replace(client, SAMPLES.documents);
  remindersApi.replace(client, SAMPLES.reminders);
}

/** First run has nothing yet: no sample meeting, routine or document either. */
export function firstRunSources(client: EngineClient): void {
  backsApi.replace(client, { proactivity: true });
  accountApi.replace(client, { ...engineRep(client), ...SAMPLES.account });
  filesApi.replace(client, SAMPLES.files);
  remindersApi.replace(client, SAMPLES.reminders);
  meetingsApi.replace(client, EMPTY.meetings);
  recordingActionsApi.replace(client, {});
  chatApi.override(client, { ...EMPTY.pageAsks, pageAsks: undefined });
  routinesApi.replace(client, EMPTY.routines);
  documentsApi.replace(client, EMPTY.documents);
}
