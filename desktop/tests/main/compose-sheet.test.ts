// The sheet's clock and Tab's window.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readingMs } from "../../src/main/compose/capsule-words";
import { HEARD_MS } from "../../src/main/compose/controller";
import { LAST_MS } from "../../src/main/compose/reading-clock";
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
    const words = "Whether Thursday works.";
    const readBefore = 1_000;
    await press(compose, "what is she asking?");
    compose.engine.answer(words);
    await vi.advanceTimersByTimeAsync(readBefore);
    compose.controller.readingPressed(true);
    await vi.advanceTimersByTimeAsync(readingMs(words) * 10);
    const whileReading = answer(compose)?.kind;
    compose.controller.readingPressed(false);
    await vi.advanceTimersByTimeAsync(readingMs(words) - readBefore - LAST_MS - 1);
    const notYet = answer(compose)?.closesAt;
    await vi.advanceTimersByTimeAsync(1);
    const last = answer(compose)?.closesAt;
    const closesAt = Date.now() + LAST_MS;
    await vi.advanceTimersByTimeAsync(LAST_MS - 1);
    const before = compose.capsule.view?.kind;
    await vi.advanceTimersByTimeAsync(1);

    expect(whileReading).toBe("answer");
    expect(notYet).toBeUndefined();
    expect(last).toBe(closesAt);
    expect(before).toBe("answer");
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
  });

  it("stays while the user reads a card decided elsewhere, and goes once they stop", async () => {
    const compose = await drafted();
    compose.controller.readingPressed(true);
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
    await vi.advanceTimersByTimeAsync(HEARD_MS - 1);
    const early = compose.capsule.view;
    await vi.advanceTimersByTimeAsync(1);

    expect(released).toEqual({
      kind: "working",
      going: false,
      line: null,
      heard: "send the review",
    });
    expect(final).toMatchObject({ kind: "working", line: null, heard: "send the review to Priya" });
    expect(early).toMatchObject({ heard: "send the review to Priya" });
    expect(compose.capsule.view).toEqual({
      kind: "working",
      going: true,
      line: "Reading the thread…",
    });
  });
});
