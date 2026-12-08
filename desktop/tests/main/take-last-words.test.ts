// A Dictate take after its key is let go, while its last words are heard.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { harness } from "./take-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);

describe("a Dictate take whose last words are being heard", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const letGo = async () => {
    const take = harness();
    let answer: (text: string) => void = () => undefined;
    take.voice.final = () =>
      new Promise((resolve) => {
        answer = resolve;
      });
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.micLive();
    take.sound(1_000);
    take.controller.handle({ kind: "finish" });
    await settle();
    return { take, answer: (text: string) => answer(text) };
  };

  it("Esc drops the take: nothing is typed, even when its text comes after", async () => {
    const { take, answer } = await letGo();
    expect(take.escape.armed).toBe(true);

    take.escape.press();
    answer("Send the deck to Maria.");
    await settle();

    expect(take.voice.cancelled).toBe(true);
    expect(take.helper.inserted).toEqual([]);
    expect(take.capsule.views.at(-1)).toEqual({ kind: "hidden" });
    expect(take.takesEnded()).toBe(1);
  });

  it("says it is still hearing after 3 s, with Esc to stop it", async () => {
    const { take, answer } = await letGo();
    expect(take.capsule.views.at(-1)).toEqual({ kind: "working", going: false, line: null });

    await vi.advanceTimersByTimeAsync(3_000);
    expect(take.capsule.views.at(-1)).toEqual({
      kind: "working",
      going: false,
      line: "Still hearing you…",
      escNow: true,
    });

    answer("Send the deck to Maria.");
    await settle();
    expect(take.helper.inserted).toEqual(["Send the deck to Maria."]);
    expect(take.escape.armed).toBe(false);
  });
});
