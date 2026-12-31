// A meeting's brief, write-up and transcript as the Calendar lists them, and which leads.
import type { CalendarMeeting } from "../../api/meetings";
import { endOf, isAllDay, isOver, startOf } from "./calendar-words";

import type { Zone } from "../../lib/day-clock";

export const LANDING_MS = 20 * 60_000;

export type DocKey = "brief" | "writeUp" | "transcript";

export type DocWhy =
  | "ready"
  | "drafting"
  | "beforeCall"
  | "notWritten"
  | "briefFailed"
  | "afterCall"
  | "landing"
  | "notRecorded"
  | "notAvailable"
  | "failed"
  | "noSpeech"
  | "noWords";

const LABEL: Record<DocWhy, string> = {
  ready: "Ready",
  drafting: "Atlas is writing it",
  beforeCall: "Before the call",
  notWritten: "Not written",
  briefFailed: "Couldn't write it",
  afterCall: "After the call",
  landing: "Nothing recorded yet",
  notRecorded: "Not recorded",
  notAvailable: "Not available",
  failed: "Couldn't write it up",
  noSpeech: "Nobody spoke",
  noWords: "No words heard",
};

export interface DocRow {
  key: DocKey;
  name: string;
  state: "ready" | "drafting" | "later";
  why: DocWhy;
  label: string;
}

export const outside = (m: CalendarMeeting) => !m.flags?.internal;

const NAME: Record<DocKey, string> = {
  brief: "The brief",
  writeUp: "The write-up",
  transcript: "The transcript",
};

const docRow = (key: DocKey, state: DocRow["state"], why: DocWhy): DocRow => ({
  key,
  name: NAME[key],
  state,
  why,
  label: LABEL[why],
});

function briefRow(m: CalendarMeeting, now: number, zone?: Zone): DocRow | null {
  if (m.brief.state === "ready") return docRow("brief", "ready", "ready");
  if (m.brief.state === "drafting") return docRow("brief", "drafting", "drafting");
  if (!outside(m) || isOver(m, now, zone) || m.brief.skip) return null;
  if (m.brief.state === "failed") return docRow("brief", "later", "briefFailed");
  if (now >= startOf(m, zone)) return docRow("brief", "later", "notWritten");
  return docRow("brief", "later", "beforeCall");
}

const UNWRITTEN: Record<
  NonNullable<NonNullable<CalendarMeeting["recording"]>["unwritten"]>,
  DocWhy
> = {
  failed: "failed",
  no_speech: "noSpeech",
  no_words: "noWords",
};

function afterRow(
  m: CalendarMeeting,
  now: number,
  key: "writeUp" | "transcript",
  zone?: Zone,
): DocRow {
  const doc = key === "writeUp" ? m.recording?.writeUp : m.recording?.transcript;
  if (doc?.state === "ready") return docRow(key, "ready", "ready");
  if (doc?.state === "drafting") return docRow(key, "drafting", "drafting");
  if (doc?.state === "failed") return docRow(key, "later", "failed");
  if (!isOver(m, now, zone)) return docRow(key, "later", "afterCall");
  const unwritten = m.recording?.unwritten;
  if (unwritten) {
    const why =
      unwritten === "failed" && key === "transcript" ? "notAvailable" : UNWRITTEN[unwritten];
    return docRow(key, "later", why);
  }
  return docRow(key, "later", now - endOf(m, zone) < LANDING_MS ? "landing" : "notRecorded");
}

export function docsOf(m: CalendarMeeting, now: number, zone?: Zone): DocRow[] {
  if (m.flags?.transcriptOnly) return isAllDay(m) ? [] : [afterRow(m, now, "transcript", zone)];
  if (isAllDay(m)) return [];
  const brief = briefRow(m, now, zone);
  const write = afterRow(m, now, "writeUp", zone);
  const trans = afterRow(m, now, "transcript", zone);
  const after = isOver(m, now, zone) || write.state === "ready";
  const briefs = brief ? [brief] : [];
  return after ? [write, trans, ...briefs] : [...briefs, write, trans];
}
