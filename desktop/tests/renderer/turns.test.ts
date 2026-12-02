// The turns store: each chat's turn as the engine says it, this window's message or Stop over it
// until the engine says again, a turn at work dropped to idle once it isn't fresh, and an older
// engine's chat read as before from the transcript and the job.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Turn, TurnStatePayload } from "../../src/contract/generated";
import { createTurns, fallbackTurn, turnOf } from "../../src/renderer/store/turns";

/** The store over an engine connection the test speaks for. */
function turnsHeard() {
  let heard: (state: TurnStatePayload) => void = () => {};
  const turns = createTurns((listener) => {
    heard = listener;
    return () => {};
  });
  turns.listen();
  const say = (turn: Turn, freshFor = 90) =>
    heard({ session_id: "acme", turn_id: "t1", turn, built_at: 0, fresh_for: freshFor });
  const now = () => turnOf(turns.$turns.get().get("acme"), { state: "idle", ended: null });
  return { turns, say, now };
}

describe("the turns store", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("holds a turn at work only while the engine says it again in time", () => {
    const { say, now } = turnsHeard();
    say({ state: "working" }, 30);
    vi.advanceTimersByTime(29_000);
    expect(now()).toEqual({ state: "working" });
    vi.advanceTimersByTime(1_000);
    expect(now()).toEqual({ state: "idle", ended: null });
  });

  it("keeps a turn waiting on the user however long, since only work goes stale", () => {
    const { say, now } = turnsHeard();
    say({ state: "waiting", on: "answer" }, 30);
    vi.advanceTimersByTime(600_000);
    expect(now()).toEqual({ state: "waiting", on: "answer" });
  });

  it("shows stopping while a Stop is on its way and gives the turn back when it is refused", () => {
    const { turns, say, now } = turnsHeard();
    say({ state: "working" });
    const giveBack = turns.stopAsked("acme");
    expect(now()).toEqual({ state: "stopping" });
    giveBack();
    expect(now()).toEqual({ state: "working" });
  });

  it("a message sent is at work until the engine says, and lets go if the engine stays quiet", () => {
    const { turns, say, now } = turnsHeard();
    say({ state: "idle", ended: "answered" }, 20);
    turns.sent("acme");
    expect(now()).toEqual({ state: "working" });
    vi.advanceTimersByTime(20_000);
    expect(now()).toEqual({ state: "idle", ended: "answered" });
  });

  it("reads an older engine's chat from the transcript and the job, never holding a sent message", () => {
    const { turns } = turnsHeard();
    turns.sent("globex");
    const idleJob = { working: false, held: null, canStop: false };
    expect(
      turnOf(turns.$turns.get().get("globex"), fallbackTurn({ streaming: false, job: idleJob })),
    ).toEqual({ state: "idle", ended: null });
    expect(fallbackTurn({ streaming: true, job: idleJob })).toEqual({ state: "working" });
    expect(fallbackTurn({ streaming: false, job: { ...idleJob, held: "Held back." } })).toEqual({
      state: "held",
    });
    expect(fallbackTurn({ streaming: false, job: { ...idleJob, canStop: true } })).toEqual({
      state: "waiting",
      on: "check",
    });
  });
});
