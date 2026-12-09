// The preview's page sources: `bun run dev`'s (api/source-map.ts), what the engine serves asked of
// the fake engine (the Rolodex, connectors, chat, the month's tally as world.ts sets it), with the
// samples' meetings, routines and documents too (api/sample.ts), and what the samples leave out
// filled in so every control has something to do: Find a time's guests, New meeting, offering
// times and sending a call's link (drafted as cards by the fake engine) and the calendar accounts
// (the fake engine's), and every waiting card's worth.
// A meeting the fake engine recorded (world-meetings.ts) is read and acted on through it, and a
// file it published (in a chat) is read from it.
import { engineSources } from "../src/renderer/api/engine-sources";
import { liveMeetingSources, type MeetingSources } from "../src/renderer/api/live-meetings";
import { publishedFileSources } from "../src/renderer/api/published-files";
import type { AtlasSources } from "../src/renderer/api/sources";
import type { Busy, FreeBusyRead } from "../src/renderer/api/meetings";
import type { EngineClient } from "../src/shared/engine-client";
import type { FakeEngine } from "../tests/renderer/fake-engine";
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
function meetings(client: EngineClient, engine: FakeEngine): Partial<MeetingSources> {
  const live = liveMeetingSources(client);
  const sample = SAMPLES.meetings;
  const engineRecording = (id: string) =>
    [...engine.calendar.records.values()].some((record) => record.id === id);
  return {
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
    ...(live.downloadTranscript !== undefined
      ? { downloadTranscript: live.downloadTranscript }
      : {}),
    ...(live.retryRecording !== undefined ? { retryRecording: live.retryRecording } : {}),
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
  };
}

/** Everything the main window reads in the preview. */
export function previewSources(client: EngineClient, engine: FakeEngine): AtlasSources {
  const served = engineSources(client, {
    proactivity: true,
    briefs: false,
    account: SAMPLES.account,
    files: SAMPLES.files,
    meetings: SAMPLES.meetings,
    routines: SAMPLES.routines,
    documents: SAMPLES.documents,
    reminders: SAMPLES.reminders,
  });
  const published = publishedFileSources(client);
  // A file Atlas published in a chat is the engine's; any other (What Atlas did's, Documents')
  // is a sample.
  const either =
    <T>(engines: (id: string) => Promise<T>, ours: (id: string) => Promise<T>) =>
    (id: string) =>
      engine.publishedFiles.has(id) ? engines(id) : ours(id);
  return {
    ...served,
    ...meetings(client, engine),
    sessionFiles: published.sessionFiles,
    file: either(published.file, served.file),
    fileBytes: either(published.fileBytes, served.fileBytes),
    fileText: either(published.fileText, served.fileText),
    fileSheets: either(published.fileSheets, served.fileSheets),
    filePdf: either(published.filePdf, served.filePdf),
    freeTime: async (guests) => freeBusy(guests),
    // The samples' suggestions, then the world's own findings (world.ts).
    routineSuggestions: async () => [
      ...(await served.routineSuggestions()),
      ...engine.work.suggestions,
    ],
  };
}
