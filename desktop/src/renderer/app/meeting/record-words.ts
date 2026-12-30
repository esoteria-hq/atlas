// A recorded meeting in words: its holes, its turns' times and where each commitment stands.
import type { ApprovalCard, ExecutionCard } from "../../../contract/generated";
import type { Commitment, MeetingRecord, MeetingView } from "../../api/meeting";
import type { CardPart } from "../../store/chat";
import { type DocRow, timeStamp, type Zone } from "../calendar";

export const recordUsable = (record: MeetingRecord | null): record is MeetingRecord =>
  !!record &&
  (record.transcript?.only
    ? record.transcript.state === "ready"
    : !record.writeUp?.failed && record.turns.length > 0);

export function captureCaveats(record: MeetingRecord, forWriteUp = true): string[] {
  const out: string[] = [];
  const ranOn = "If the call ran on, the last part is not here.";
  const cap = record.capture;
  if (cap?.endedBy === "schedule")
    out.push(`Atlas stopped recording at the scheduled end. ${ranOn}`);
  else if (cap?.endedBy === "quit") {
    out.push(`Atlas closed while the call was still going, so the recording stops there. ${ranOn}`);
  } else if (cap?.endedBy === "external") {
    out.push(
      `The recording was cut off before the call ended (stopped from outside Atlas, or the recorder failed). ${ranOn}`,
    );
  }
  const stalled = cap?.stalledMs && cap.stalledMs > 0 ? cap.stalledMs : 0;
  const otherLoss = (cap?.lossMs ?? 0) - stalled;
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
  if (cap?.micSilent)
    out.push("Your microphone was not captured, so this is the other side of the call only.");
  if (forWriteUp && record.writeUp?.truncated) {
    out.push("The write-up does not cover the whole transcript. Atlas ran out of room writing it.");
  }
  if (forWriteUp && record.writeUp?.unchecked) {
    out.push(
      "Atlas could not fact-check this write-up against the transcript, so read it with care.",
    );
  }
  return out;
}

/** By the transcript of a call whose mic heard the far end through the user's speakers:
 * what makes the next one cleaner. */
export const headphonesNextTime =
  "Atlas heard your speakers in your microphone on this call. Headphones next time give a cleaner transcript.";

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

export const turnClock = (atSec: number | null, startedAt: number, zone: Zone) =>
  atSec === null ? null : timeStamp(startedAt + atSec * 1000, zone);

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

export function stillLanding({ meeting: m, record }: MeetingView): boolean {
  return (
    m.recording?.transcript?.state === "drafting" ||
    m.recording?.writeUp?.state === "drafting" ||
    !!record?.writeUp?.writing ||
    !!record?.yours.some((c) => c.filed === "pending")
  );
}

/** What the write-up tab says while there is no write-up to show. */
export function writeUpSaid(row: DocRow, record: MeetingRecord | null): string {
  if (row.state === "drafting" || record?.writeUp?.writing)
    return "Atlas is writing it up from the recording.";
  if (record?.writeUp?.failed) return "Recorded, but Atlas couldn't write it up.";
  if (row.why === "failed") return "Atlas couldn't write this meeting up.";
  if (record?.writeUp?.skipped === "no_speech") return "Recorded, but nobody spoke.";
  if (record?.writeUp?.skipped === "no_words") {
    return "Recorded, but Atlas couldn't make out any words in it, so there is no write-up.";
  }
  if (row.state === "ready") return "Reading the write-up.";
  if (row.why === "afterCall")
    return "After the call: what was decided and what you owe, from the recording.";
  if (row.why === "landing") return "Nothing recorded has landed yet.";
  return "Nothing was recorded, so there is no write-up.";
}

/** What the transcript tab says while there is no transcript to show. */
export function transcriptSaid(row: DocRow, record: MeetingRecord | null): string {
  if (record?.transcript?.only) {
    if (record.transcript.state === "pending")
      return "The recording is saved. Waiting to transcribe it.";
    if (record.transcript.state === "transcribing") return "Atlas is transcribing the recording.";
    if (record.transcript.state === "failed")
      return record.transcript.problem || "Atlas couldn't transcribe this recording. Try again.";
  }
  if (row.state === "drafting" || record?.writeUp?.writing)
    return "Atlas is writing it from the recording.";
  if (record?.writeUp?.failed) return "Recorded, but Atlas couldn't write this one up.";
  if (record?.writeUp?.skipped === "no_speech")
    return "Nobody spoke on this recording, so there is no transcript.";
  if (record?.writeUp?.skipped === "no_words") {
    return "Atlas couldn't make out any words on this recording (a language it can't transcribe yet, or music).";
  }
  if (row.state === "ready") return "Reading the transcript.";
  if (row.why === "afterCall") return "After the call, from the recording.";
  if (row.why === "landing") return "Nothing recorded has landed yet.";
  return "Nothing was recorded for this one.";
}

export const hostOf = (url: string) => /^https?:\/\/([^/]+)/i.exec(url)?.[1] ?? url;

const norm = (text: string | null | undefined) => text?.trim().toLowerCase() ?? "";

/** Waiting approval cards created from this meeting or its write-up. */
export function cardsFromMeeting(
  parts: readonly CardPart[],
  works: readonly ExecutionCard[],
  meeting: {
    id: string;
    title: string;
    recordId: string;
    writeUpId?: string | null;
    sessionId?: string | null;
  },
): CardPart[] {
  const title = norm(meeting.title);
  const briefTitle = title ? `post-meeting brief: ${title}` : "";
  const ids = new Set(
    [meeting.id, meeting.recordId, meeting.writeUpId].filter((id): id is string => !!id),
  );
  const workIds = new Set<string>();
  const sessions = new Set<string>();
  if (meeting.sessionId) sessions.add(meeting.sessionId);
  for (const id of ids) sessions.add(id);

  for (const work of works) {
    const matchesOrigin = ids.has(work.origin.id);
    const matchesBrief =
      work.routine_id === "brief:post" && !!briefTitle && norm(work.title) === briefTitle;
    const matchesSession = !!meeting.sessionId && work.task.session_id === meeting.sessionId;
    if (matchesOrigin || matchesBrief || matchesSession) {
      workIds.add(work.id);
      if (work.task.session_id) sessions.add(work.task.session_id);
    }
  }

  return parts.filter(({ card }) => {
    if (card.status !== "pending") return false;
    if (sessions.has(card.session_id)) return true;
    if (card.execution_id && workIds.has(card.execution_id)) return true;
    if (title && norm(card.about?.item?.title) === title) return true;
    if (briefTitle && norm(card.about?.routine) === briefTitle) return true;
    return false;
  });
}

/** Muted verb prefix paired with a card's Ink outcome without repeating its leading verb. */
export function cardVerb(card: Pick<ApprovalCard, "yes_word">, outcome: string): string {
  const word = card.yes_word.trim();
  if (!word) return "Ready";
  const lowerOutcome = outcome.trim().toLowerCase();
  const lowerWord = word.toLowerCase();
  if (lowerOutcome === lowerWord || lowerOutcome.startsWith(`${lowerWord} `)) return "Ready";
  return word;
}
