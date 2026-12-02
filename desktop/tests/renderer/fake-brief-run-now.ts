// Run it now on Atlas's own briefs, answered as the engine answers it (atlas/api/brief_run_now.py):
// the pre-meeting brief needs the next meeting with outside guests in the next 7 days, the write-up
// a recorded meeting; with neither it says so in a sentence (with no calendar, the calendar's
// connector to connect), and an unreadable calendar is refused.
import type { RoutineRunResult } from "../../src/contract/generated";
import type { FakeMeetingEngine } from "./fake-meeting-engine";

const WEEK_MS = 7 * 86_400_000;

export type BriefRunNow = { result: RoutineRunResult } | { refusal: string };

export function briefRunNow(calendar: FakeMeetingEngine, routineId: string): BriefRunNow {
  const started = { result: { status: "started", task_id: `run-${routineId}` } } as const;
  if (routineId === "brief:pre") {
    const rep = calendar.accounts[0]?.address;
    if (!rep)
      return nothing("Connect your calendar so Atlas can find your next meeting.", "google");
    if (calendar.problem)
      return { refusal: "Atlas couldn't read your calendar just now. Try again shortly." };
    const ours = rep.split("@")[1];
    const now = Date.now();
    const next = calendar.meetings.find(
      (m) =>
        Date.parse(m.start) > now &&
        Date.parse(m.start) < now + WEEK_MS &&
        !m.declined &&
        !m.all_day &&
        m.attendees.some((a) => a !== rep && a.split("@")[1] !== ours),
    );
    return next ? started : nothing("You have no meeting with outside guests in the next 7 days.");
  }
  if (routineId === "brief:post") {
    const recorded = [...calendar.records.values()].some((r) => r.state === "ready");
    return recorded ? started : nothing("You have no recorded meeting to write up yet.");
  }
  return started;
}

function nothing(said: string, connect: string | null = null): BriefRunNow {
  return { result: { status: "nothing", task_id: null, said, connect } };
}
