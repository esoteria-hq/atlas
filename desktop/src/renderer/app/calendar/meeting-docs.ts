// A meeting's brief, write-up and transcript, as the Calendar lists them (old Atlas
// apps/desktop/src/renderer/views/atlas/CalendarData.ts `docsOf`; old Atlas ADR-1854): where each
// stands, said in a word, and which leads: the brief before the call, the write-up after it.
import type { Meeting } from "../../api/meetings";
import { endOf, isAllDay, isOver, startOf } from "./calendar-words";

/** How long after a call a recording may still be landing. */
export const LANDING_MS = 20 * 60_000;

export type DocKey = "brief" | "writeUp" | "transcript";

/** Why a document stands where it does: written, being written, when the brief will be (or that
 * it wasn't), and for the write-up and transcript, the call still to come or why there is none. */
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
  /** "The brief", "The write-up", "The transcript". */
  name: string;
  /** Ready opens it; drafting opens it and says Atlas is writing; later is a fact said. */
  state: "ready" | "drafting" | "later";
  why: DocWhy;
  /** Why, in a word or three: "Before the call". */
  label: string;
}

/** Someone from outside the rep's team is on it. */
export const outside = (m: Meeting) => !m.internal;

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

function briefRow(m: Meeting, now: number): DocRow | null {
  if (m.brief.state === "ready") return docRow("brief", "ready", "ready");
  if (m.brief.state === "drafting") return docRow("brief", "drafting", "drafting");
  if (!outside(m) || isOver(m, now) || m.brief.skip) return null;
  if (m.brief.state === "failed") return docRow("brief", "later", "briefFailed");
  if (now >= startOf(m)) return docRow("brief", "later", "notWritten");
  // The engine briefs a first meeting with someone outside the day before and any other an hour
  // before; which this is is the engine's to know, so the row says what holds for both.
  return docRow("brief", "later", "beforeCall");
}

const UNWRITTEN: Record<NonNullable<Meeting["unwritten"]>, DocWhy> = {
  failed: "failed",
  no_speech: "noSpeech",
  no_words: "noWords",
};

function afterRow(m: Meeting, now: number, key: "writeUp" | "transcript"): DocRow {
  const doc = key === "writeUp" ? m.writeUp : m.transcript;
  if (doc?.state === "ready") return docRow(key, "ready", "ready");
  if (doc?.state === "drafting") return docRow(key, "drafting", "drafting");
  if (doc?.state === "failed") return docRow(key, "later", "failed");
  if (!isOver(m, now)) return docRow(key, "later", "afterCall");
  if (m.unwritten) {
    // The write-up failed; the transcript isn't on the page either.
    const why =
      m.unwritten === "failed" && key === "transcript" ? "notAvailable" : UNWRITTEN[m.unwritten];
    return docRow(key, "later", why);
  }
  return docRow(key, "later", now - endOf(m) < LANDING_MS ? "landing" : "notRecorded");
}

/** The brief, the write-up and the transcript: before the call the brief leads; once it is over
 * (or written up) the write-up does. A whole-day marker has none. */
export function docsOf(m: Meeting, now: number): DocRow[] {
  if (m.transcriptOnly) return isAllDay(m) ? [] : [afterRow(m, now, "transcript")];
  if (isAllDay(m)) return [];
  const brief = briefRow(m, now);
  const write = afterRow(m, now, "writeUp");
  const trans = afterRow(m, now, "transcript");
  const after = isOver(m, now) || write.state === "ready";
  const briefs = brief ? [brief] : [];
  return after ? [write, trans, ...briefs] : [...briefs, write, trans];
}
