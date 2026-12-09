// What a Compose press heard goes straight to Atlas without pausing for a Send click.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { composeHarness } from "./compose-harness";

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

describe("over Atlas's own window", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("words go straight to the window without waiting in a review sheet", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.atlasWindow.answer = { kind: "sent", to: "new-chat" };

    await press(compose, "Which emails went out this month?");

    expect(compose.atlasWindow.handed).toEqual(["Which emails went out this month?"]);
    expect(compose.capsule.views.some((view) => (view as { kind: string }).kind === "review")).toBe(
      false,
    );
    expect(compose.capsule.view).toEqual({ kind: "done", words: null });
    expect(compose.controller.active).toBe(false);
  });

  it("a card's word the window acts on itself runs at once", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.atlasWindow.answer = {
      kind: "acted",
      notice: "Adding the routine.",
      short: "Adding the routine.",
    };

    await press(compose, "Add it");

    expect(compose.capsule.view).toEqual({ kind: "done", words: "Adding the routine." });
  });
});

describe("over another app", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("words go straight to Atlas and show the model's answer above the capsule", async () => {
    const compose = composeHarness();

    await press(compose, "summarise this thread");

    expect(compose.capsule.views.some((view) => (view as { kind: string }).kind === "review")).toBe(
      false,
    );
    expect(compose.engine.presses.map((each) => each.instruction)).toEqual([
      "summarise this thread",
    ]);
    compose.engine.answer("Summary ready.");
    expect(compose.capsule.view).toMatchObject({ kind: "answer", text: "Summary ready." });
  });
});
