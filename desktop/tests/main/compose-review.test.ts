// What a Compose press heard waits in the capsule for the user's Send before it goes anywhere as
// their words: Send (a click; the capsule takes no Return from other apps) sends it, Esc drops it. A card's word or a page's phrase, which the
// window acts on itself (with its own Undo), never waits.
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

  it("words the window would send wait in the capsule; Send sends them, confirmed", async () => {
    const compose = composeHarness({ sends: "by hand" });
    compose.atlasInFront(true);
    compose.atlasWindow.answer = { kind: "review" };
    compose.atlasWindow.confirmedAnswer = { kind: "sent", to: "new-chat" };

    await press(compose, "Which emails went out this month?");

    expect(compose.capsule.view).toMatchObject({
      kind: "review",
      words: "Which emails went out this month?",
    });
    expect(compose.atlasWindow.confirmed).toEqual([false]);
    expect(compose.escape.armed).toBe(true);

    compose.controller.sendPressed();
    await settle();

    expect(compose.atlasWindow.handed).toEqual([
      "Which emails went out this month?",
      "Which emails went out this month?",
    ]);
    expect(compose.atlasWindow.confirmed).toEqual([false, true]);
    expect(compose.capsule.view).toEqual({ kind: "done", words: null });
    expect(compose.controller.active).toBe(false);
  });

  it("Esc drops the words: nothing is sent", async () => {
    const compose = composeHarness({ sends: "by hand" });
    compose.atlasInFront(true);
    compose.atlasWindow.answer = { kind: "review" };

    await press(compose, "what does Marcus want?");
    compose.escape.press();
    await settle();

    expect(compose.atlasWindow.confirmed).toEqual([false]);
    expect(compose.engine.presses).toEqual([]);
    expect(compose.controller.active).toBe(false);
  });

  it("✕ in the capsule drops them as Esc does", async () => {
    const compose = composeHarness({ sends: "by hand" });
    compose.atlasInFront(true);
    compose.atlasWindow.answer = { kind: "review" };
    compose.atlasWindow.confirmedAnswer = { kind: "sent", to: "chat" };

    await press(compose, "what does Marcus want?");
    compose.controller.closePressed();
    await settle();

    expect(compose.atlasWindow.confirmed).toEqual([false]);
    expect(compose.controller.active).toBe(false);
  });

  it("a card's word the window acts on itself never waits", async () => {
    const compose = composeHarness({ sends: "by hand" });
    compose.atlasInFront(true);
    compose.atlasWindow.answer = {
      kind: "acted",
      notice: "Adding the routine.",
      short: "Adding the routine.",
    };

    await press(compose, "Add it");

    expect(compose.atlasWindow.confirmed).toEqual([false]);
    expect(compose.capsule.view).toEqual({ kind: "done", words: "Adding the routine." });
  });
});

describe("over another app", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("the words wait in the capsule and reach Atlas only once sent", async () => {
    const compose = composeHarness({ sends: "by hand" });

    await press(compose, "summarise this thread");

    expect(compose.capsule.view).toMatchObject({ kind: "review", words: "summarise this thread" });
    expect(compose.engine.presses).toEqual([]);

    compose.controller.sendPressed();
    await settle();

    expect(compose.engine.presses.map((each) => each.instruction)).toEqual([
      "summarise this thread",
    ]);
  });

  it("Esc drops them before Atlas sees them", async () => {
    const compose = composeHarness({ sends: "by hand" });

    await press(compose, "summarise this thread");
    compose.escape.press();
    await settle();

    expect(compose.engine.presses).toEqual([]);
    expect(compose.controller.active).toBe(false);
  });
});
