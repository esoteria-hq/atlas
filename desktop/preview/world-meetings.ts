// A call the engine recorded and wrote up, in the preview's fake engine: its write-up in parts with
// the rep's promises (one Atlas can do, one where it needs an answer) and Priya's, so Ask Atlas to
// do it, Tell Atlas, the thumbs, and renaming a speaker then Rewrite the write-up and its Undo all
// go through the engine's write_up methods.
import type { FakeEngine } from "../tests/renderer/fake-engine";

export const RECORDED_CALL = "Acme renewal: pricing";

/** The call ended an hour ago. */
export function seedRecordedCall(engine: FakeEngine): void {
  const start = new Date(Date.now() - 2 * 3600_000).toISOString();
  const end = new Date(Date.now() - 3600_000).toISOString();
  engine.calendar.meetings.push({
    id: "acme-pricing",
    title: RECORDED_CALL,
    start,
    end,
    attendees: ["priya@acme.com"],
    join_url: "https://meet.google.com/acm-ernw-prc",
    briefs_enabled: true,
    write_up_state: "ready",
    write_up_id: "acme-pricing-write-up",
    transcript_state: "ready",
    brief_state: "absent",
  });
  engine.calendar.records.set("acme-pricing", {
    id: "acme-pricing-take",
    meeting_id: "acme-pricing",
    title: RECORDED_CALL,
    state: "ready",
    started_at: start,
    ended_at: end,
    turns: [
      { at_sec: 14, speaker: "You", text: "I'll send the multi-year price in writing by Friday." },
      { at_sec: 52, speaker: "Speaker 2", text: "Then we move to a three-year term, agreed." },
      { at_sec: 75, speaker: "You", text: "And I'll share the pilot deck after this." },
      { at_sec: 96, speaker: "Speaker 2", text: "I'll confirm the board date next week." },
    ],
    write_up: {
      write_up_id: "acme-pricing-write-up",
      summary: "Priya takes the three-year renewal to the board once the price is in writing.",
      decisions: ["Acme moves to a three-year term."],
      risks: [
        {
          text: "The board may not meet before the quarter ends.",
          basis: "inferred",
          quote: null,
        },
      ],
      promises: [
        {
          index: 0,
          whose: "user",
          who: "Priya",
          task: "Send the multi-year price in writing",
          quote: "I'll send the multi-year price in writing by Friday.",
          condition: null,
          due: "Friday",
          doer: "atlas",
          needs: null,
        },
        {
          index: 1,
          whose: "user",
          who: "Priya",
          task: "Share the pilot results deck",
          quote: "I'll share the pilot deck after this.",
          condition: null,
          due: null,
          doer: "atlas",
          needs: "Which deck?",
        },
        {
          index: 2,
          whose: "theirs",
          who: "Priya Shah",
          task: "Confirm the board date",
          quote: "I'll confirm the board date next week.",
          condition: null,
          due: "next week",
          doer: null,
          needs: null,
        },
      ],
      unbacked: [],
      moments: ["Where did Priya agree to the three-year term?"],
    },
  });
  engine.calendar.rewrite = {
    summary:
      "Priya Shah takes the three-year renewal to Acme's board once the price is in writing.",
    decisions: ["Acme moves to a three-year term."],
    risks: [
      {
        text: "The board may not meet before the quarter ends.",
        basis: "inferred",
        quote: null,
      },
    ],
    promises: [],
    unbacked: [],
  };
}
