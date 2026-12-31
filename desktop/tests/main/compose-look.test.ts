// The look, named: what Atlas looked at shows while it works and stays on the answer.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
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
const answer = (compose: Harness) =>
  compose.capsule.view as Extract<CapsuleView, { kind: "answer" }> | undefined;
const lines = (compose: Harness) =>
  compose.capsule.views.flatMap((v) => (v.kind === "working" && v.line ? [v.line] : []));

describe("the look, named", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("a press in Atlas's window and what needs me carry none", async () => {
    const inAtlas = composeHarness();
    inAtlas.atlasInFront(true);
    await press(inAtlas, "what does this page say?");
    inAtlas.engine.answer("It lists your routines.");
    expect(answer(inAtlas)?.seen).toBeUndefined();
    const needs = composeHarness();
    await press(needs, "what needs me?");
    expect(answer(needs)?.seen).toBeUndefined();
  });

  it("never says Looking at over a never-look window", async () => {
    const compose = composeHarness();
    compose.helper.capture = {
      app: "Firefox",
      picture: { kind: "none", reason: "unchecked_browser" },
    };
    await press(compose, "what is this?");
    await vi.advanceTimersByTimeAsync(700);
    expect(lines(compose).filter((l) => /Looking at|Can't see/.test(l))).toEqual([]);
  });
});

describe("when Atlas could not look", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const noImage = (reason: string) => ({ kind: "none" as const, reason });
  const row = async (capture: Harness["helper"]["capture"], accessibility = true) => {
    const compose = composeHarness({ accessibility });
    compose.helper.capture = capture;
    await press(compose, "what is this?");
    compose.engine.answer("Here is what I can tell.");
    await settle();
    return { compose, seen: answer(compose)?.seen };
  };

  it("Allow opens its settings once and the capsule goes, fast", async () => {
    const { compose } = await row({ app: "Mail", picture: noImage("screen_recording_denied") });
    compose.controller.seenActPressed();
    compose.controller.seenActPressed();
    expect(compose.settingsOpened).toEqual(["screen-settings"]);
    expect(compose.capsule.view).toEqual({ kind: "hidden", closing: "fast" });
  });
});
