// The sheet's clock and Tab's window (FIX-SPEC-PILL P7): an answer stays while the user reads it
// (the pointer in the sheet or text selected), and in its last five seconds the sheet is told when
// it closes; Tab types it in for its first 30 seconds only, then goes back to the apps; the foot
// names the app it types into.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
import { drafted } from "./compose-card-press";
import { composeHarness, draftedCard } from "./compose-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);
type Harness = ReturnType<typeof composeHarness>;

async function press(compose: Harness, words: string): Promise<void> {
  compose.voice.final = async () => words;
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
}
const answer = (compose: Harness) =>
  compose.capsule.view as Extract<CapsuleView, { kind: "answer" }> | undefined;

describe("the answer's clock", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("stops while the user reads, goes on after, and says its last five seconds", async () => {
    const compose = composeHarness();
    await press(compose, "what is she asking?");
    compose.engine.answer("Whether Thursday works.");
    // 3 words: written out 135 ms, then read at least 8 s.
    await vi.advanceTimersByTimeAsync(1_000);
    compose.controller.readingPressed(true);
    await vi.advanceTimersByTimeAsync(60_000);
    const whileReading = answer(compose)?.kind;
    compose.controller.readingPressed(false);
    await vi.advanceTimersByTimeAsync(2_200);
    const last = answer(compose)?.closesAt;
    await vi.advanceTimersByTimeAsync(4_900);
    const before = compose.capsule.view?.kind;
    await vi.advanceTimersByTimeAsync(100);

    expect(whileReading).toBe("answer");
    expect(last).toBeTypeOf("number");
    expect(before).toBe("answer");
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
  });

  it("stays while the user reads a card decided elsewhere, and goes once they stop", async () => {
    const compose = await drafted();
    compose.controller.readingPressed(true);
    // Decided in Needs you while the user reads it: the sheet says so on a clock of its own.
    compose.engine.send("approval.update", { card: draftedCard({ status: "sending" }) });
    await vi.advanceTimersByTimeAsync(120_000);
    const whileReading = compose.capsule.view?.kind;
    compose.controller.readingPressed(false);
    await vi.advanceTimersByTimeAsync(120_000);

    expect(whileReading).toBe("answer");
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
  });

  it("names the app Tab types into", async () => {
    const compose = composeHarness();
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");
    expect(answer(compose)).toMatchObject({ insertable: true, app: "Google Chrome" });
  });

  it("gives Tab back to the apps after 30 seconds, and stops naming it; Copy stays", async () => {
    const compose = composeHarness();
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");
    compose.controller.readingPressed(true);
    await vi.advanceTimersByTimeAsync(29_999);
    const armed = compose.tab.armed;
    await vi.advanceTimersByTimeAsync(1);

    expect(armed).toBe(true);
    expect(compose.tab.armed).toBe(false);
    expect(answer(compose)).toMatchObject({ kind: "answer", insertable: false });
  });
});

describe("the heard line (P10, D2)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("shows the partial on release, then the final words, until the first Status line", async () => {
    const compose = composeHarness();
    compose.voice.final = async () => "send the review to Priya";
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.voice.handlers?.onPartial("send the review");
    compose.controller.handle({ kind: "finish" });
    const released = compose.capsule.views.find((view) => view.kind === "working");
    await settle();
    const final = compose.capsule.view;
    compose.engine.send("status_line.set", { text: "Reading the thread" });
    await vi.advanceTimersByTimeAsync(0);
    const early = compose.capsule.view;
    await vi.advanceTimersByTimeAsync(600);

    expect(released).toEqual({
      kind: "working",
      going: false,
      line: null,
      heard: "send the review",
    });
    expect(final).toMatchObject({ kind: "working", line: null, heard: "send the review to Priya" });
    // At least 600 ms before a Status line takes its place.
    expect(early).toMatchObject({ heard: "send the review to Priya" });
    expect(compose.capsule.view).toEqual({
      kind: "working",
      going: true,
      line: "Reading the thread…",
    });
  });
});
