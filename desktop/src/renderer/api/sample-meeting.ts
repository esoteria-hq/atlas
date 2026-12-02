// Sample meeting pages for development (see sample.ts): yesterday's Acme check-in recorded and
// written up (commitments, what Priya owes, the transcript), and every other sample meeting as its
// calendar row with what its invite says. Renames, verdicts and filed commitments last until a
// reload.
import type { MeetingRecord, MeetingView } from "./meeting";
import { sampleMeetings } from "./sample-meetings";

const ACME: () => MeetingRecord = () => {
  const start = new Date();
  start.setDate(start.getDate() - 1);
  start.setHours(15, 1, 0, 0);
  return {
    id: "rec-acme",
    title: null,
    startedAt: start.getTime(),
    endedAt: start.getTime() + 41 * 60_000,
    summary:
      "Priya will take the **multi-year renewal** to Acme's board if the price is in writing. She asked about a second procurement seat; the pilot results carried the call.",
    decisions: [
      "Acme moves to a three-year term if the board agrees.",
      "Pricing stays at this year's rate.",
    ],
    risks: [{ text: "The board meets next week; a late quote misses it.", basis: "inferred" }],
    yours: [
      {
        index: 0,
        task: "Send the multi-year price in writing",
        quote: "If I have it in writing by Friday I can take it to the board.",
        due: "Friday",
        doer: "atlas",
        needs: null,
        filed: null,
      },
      {
        index: 1,
        task: "Share the pilot results deck",
        doer: "atlas",
        needs: "Which deck: the one from June, or the updated one?",
        filed: null,
      },
      { index: 2, task: "Call Priya after the board meets", doer: "you" },
    ],
    unconfirmed: [],
    theirs: [{ who: "Priya Shah", task: "Confirm the board date", due: "Monday" }],
    unbacked: [],
    verdict: null,
    turns: [
      {
        atSec: 4,
        speaker: "Priya Shah",
        text: "Thanks for making time. The board wants the renewal settled.",
      },
      {
        atSec: 21,
        speaker: "Speaker 2",
        text: "Of course. Where did the pilot land for your team?",
      },
      {
        atSec: 48,
        speaker: "Priya Shah",
        text: "Well. Everyone's on it. The question is price over three years.",
      },
      {
        atSec: 95,
        speaker: "Priya Shah",
        text: "If I have it in writing by Friday I can take it to the board.",
      },
      {
        atSec: 120,
        speaker: "Speaker 2",
        text: "You'll have it by Friday, with this year's rate held.",
      },
    ],
  };
};

const names = new Map<string, string>();
const speakers = new Map<string, string>();

export async function sampleMeeting(id: string): Promise<MeetingView | null> {
  const day = 86_400_000;
  const meeting = (
    await sampleMeetings(Date.now() - 30 * day, Date.now() + 30 * day)
  )?.meetings.find((m) => m.id === id);
  if (!meeting) return null;
  if (id !== "m-acme") {
    return {
      meeting,
      location: meeting.joinUrl ? null : "Your office",
      agenda:
        id === "m-globex"
          ? "Renewal terms for next year.\nPricing, seats, and the support plan."
          : null,
      record: null,
    };
  }
  const record = ACME();
  const turns = record.turns.map((turn) => ({
    ...turn,
    speaker: turn.speaker ? (speakers.get(turn.speaker) ?? turn.speaker) : null,
  }));
  return { meeting, record: { ...record, title: names.get(record.id) ?? null, turns } };
}

export async function sampleRenameMeeting(recordId: string, name: string) {
  names.set(recordId, name);
  return null;
}

export async function sampleRenameSpeaker(_recordId: string, from: string, to: string) {
  speakers.set(from, to);
}

export const sampleRewriteWriteUp = async () => undefined;
export const sampleUndoRewrite = async () => undefined;
export const sampleTellAtlas = async () => "filed" as const;
export const sampleRateWriteUp = async () => undefined;
