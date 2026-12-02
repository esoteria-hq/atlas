// A recorded meeting in words (old Atlas apps/desktop/src/renderer/views/atlas/MeetingRecord.ts and
// MeetingDocs.tsx; old Atlas ADR-786, ADR-1011, ADR-1854, ADR-1939): the holes in the recording, the
// lines the write-up's check took out, a turn's time, where each of the rep's commitments stands,
// whether the page is still waiting on Atlas, what the write-up and transcript tabs say before
// there is one, and the headphones suggestion after a call on the speakers.
import type { Commitment, MeetingRecord, MeetingView } from "../../api/meeting";
import { type DocRow, timeOfDay } from "../calendar";

/** A record Atlas can read from: not failed, and with turns. */
export const recordUsable = (record: MeetingRecord | null): record is MeetingRecord =>
  !!record &&
  (record.transcriptOnly
    ? record.transcriptState === "ready"
    : !record.failed && record.turns.length > 0);

/** One sentence per hole the recording has, its own first (how it ended, lost audio, the rep's
 * silent mic), then the write-up's. Empty for a whole recording. */
export function captureCaveats(record: MeetingRecord, forWriteUp = true): string[] {
  const out: string[] = [];
  const ranOn = "If the call ran on, the last part is not here.";
  if (record.endedBy === "schedule")
    out.push(`Atlas stopped recording at the scheduled end. ${ranOn}`);
  else if (record.endedBy === "quit") {
    out.push(`Atlas closed while the call was still going, so the recording stops there. ${ranOn}`);
  } else if (record.endedBy === "external") {
    out.push(
      `The recording was cut off before the call ended (stopped from outside Atlas, or the recorder failed). ${ranOn}`,
    );
  }
  const stalled = record.stalledMs && record.stalledMs > 0 ? record.stalledMs : 0;
  const otherLoss = (record.captureLossMs ?? 0) - stalled;
  if (otherLoss >= 30_000) {
    const lost = Math.max(1, Math.round(otherLoss / 60_000));
    const span = Math.round((record.endedAt - record.startedAt) / 60_000);
    out.push(
      `The recorder lost about ${lost} min of this ${span > 0 ? `${span} min ` : ""}call, so the transcript has gaps.`,
    );
  }
  if (stalled > 0) {
    const said =
      stalled < 60_000
        ? `${Math.max(1, Math.round(stalled / 1000))} seconds`
        : `${Math.round(stalled / 60_000)} min`;
    out.push(
      `Atlas stopped hearing the call for about ${said} (an audio device changed), so that part is missing.`,
    );
  }
  if (record.micSilent)
    out.push("Your microphone was not captured, so this is the other side of the call only.");
  if (forWriteUp && record.truncated) {
    out.push("The write-up does not cover the whole transcript. Atlas ran out of room writing it.");
  }
  if (forWriteUp && record.unchecked) {
    out.push(
      "Atlas could not fact-check this write-up against the transcript, so read it with care.",
    );
  }
  return out;
}

/** By the transcript of a call whose mic heard the far end through the user's speakers (GLOSSARY,
 * Speaker bleed): what makes the next one cleaner. */
export const headphonesNextTime =
  "Atlas heard your speakers in your microphone on this call. Headphones next time give a cleaner transcript.";

/** The write-up's sections as the page names them. */
const SECTION_WORDS: Readonly<Record<string, string>> = {
  summary: "Summary",
  decisions: "Decided",
  actions: "Commitments",
  keyPoints: "Key points",
  objections: "Objections",
  risks: "Risks",
  topics: "Topics",
  quotes: "Quotes",
};

/** What the write-up's check took out, for one quiet fold under it; null when nothing was. */
export function unbackedFold(record: MeetingRecord) {
  const n = record.unbacked.length;
  if (n === 0) return null;
  return {
    label: `Atlas took out ${n} line${n === 1 ? "" : "s"} of this write-up it could not back up from the transcript.`,
    rows: record.unbacked.map((row) => ({
      section: SECTION_WORDS[row.section] ?? "Write-up",
      line: row.line,
    })),
  };
}

/** A turn's time as a person reads it: when the recording started plus its seconds. */
export const turnClock = (atSec: number | null, startedAt: number) =>
  atSec === null ? null : timeOfDay(startedAt + atSec * 1000);

/** Where one of the rep's commitments stands: from what was filed first, then this page's own
 * press, then who does it. Done only once the engine says something of it went out or was made;
 * a card or question in its chat waits on the rep. */
export function commitmentState(
  c: Commitment,
  filedHere: boolean,
): "ask" | "needs" | "filed" | "waiting" | "done" | "yours" {
  if (c.filed === "done") return "done";
  if (c.filed === "waiting") return "waiting";
  if (c.filed === "pending" || filedHere) return "filed";
  if (c.filed === "failed" || c.doer === "atlas") return c.needs ? "needs" : "ask";
  return "yours";
}

/** The page waits on Atlas: a write-up being written, or a commitment Atlas is on. */
export function stillLanding({ meeting: m, record }: MeetingView): boolean {
  return (
    m.transcript?.state === "drafting" ||
    m.writeUp?.state === "drafting" ||
    !!record?.writing ||
    !!record?.yours.some((c) => c.filed === "pending")
  );
}

/** What the write-up tab says while there is no write-up to show. */
export function writeUpSaid(
  row: DocRow,
  record: MeetingRecord | null,
  unreadable: boolean,
): string {
  if (row.state === "drafting" || record?.writing)
    return "Atlas is writing it up from the recording.";
  if (unreadable) return "Atlas can't read this write-up right now. It tries again on its own.";
  if (record?.failed) return "Recorded, but Atlas couldn't write it up.";
  if (row.why === "failed") return "Atlas couldn't write this meeting up.";
  if (record?.skipped === "no_speech") return "Recorded, but nobody spoke.";
  if (record?.skipped === "no_words") {
    return "Recorded, but Atlas couldn't make out any words in it, so there is no write-up.";
  }
  if (row.state === "ready") return "Reading the write-up.";
  if (row.why === "afterCall")
    return "After the call: what was decided and what you owe, from the recording.";
  if (row.why === "landing") return "Nothing recorded has landed yet.";
  return "Nothing was recorded, so there is no write-up.";
}

/** What the transcript tab says while there is no transcript to show. */
export function transcriptSaid(
  row: DocRow,
  record: MeetingRecord | null,
  unreadable: boolean,
): string {
  if (record?.transcriptOnly) {
    if (record.transcriptState === "pending")
      return "The recording is saved. Waiting to transcribe it.";
    if (record.transcriptState === "transcribing") return "Atlas is transcribing the recording.";
    if (record.transcriptState === "failed")
      return record.problem || "Atlas couldn't transcribe this recording. Try again.";
  }
  if (row.state === "drafting" || record?.writing) return "Atlas is writing it from the recording.";
  if (unreadable) return "Atlas can't read this transcript right now. It tries again on its own.";
  if (record?.failed) return "Recorded, but Atlas couldn't write this one up.";
  if (record?.skipped === "no_speech")
    return "Nobody spoke on this recording, so there is no transcript.";
  if (record?.skipped === "no_words") {
    return "Atlas couldn't make out any words on this recording (a language it can't transcribe yet, or music).";
  }
  if (row.state === "ready") return "Reading the transcript.";
  if (row.why === "afterCall") return "After the call, from the recording.";
  if (row.why === "landing") return "Nothing recorded has landed yet.";
  return "Nothing was recorded for this one.";
}

/** A link's site: "meet.google.com". */
export const hostOf = (url: string) => /^https?:\/\/([^/]+)/i.exec(url)?.[1] ?? url;
