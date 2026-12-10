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

  it("says Looking at {name} once the picture is taken, then the engine's line takes over", async () => {
    const compose = composeHarness();
    compose.helper.capture = {
      app: "Google Chrome",
      page: { url: "https://www.amplitude.com/chart/1" },
      picture: { kind: "image", image: { media_type: "image/jpeg", data: "/9j/p" } },
    };
    await press(compose, "what is this chart?");
    await vi.advanceTimersByTimeAsync(700);
    expect(lines(compose)).toContain("Looking at amplitude.com");
    compose.engine.send("status_line.set", { text: "Reading the chart" });
    await vi.advanceTimersByTimeAsync(900);
    expect(compose.capsule.view).toMatchObject({ kind: "working", line: "Reading the chart…" });
  });

  it("carries the look on the answer as a row", async () => {
    const compose = composeHarness();
    compose.helper.capture = {
      app: "Mail",
      picture: { kind: "image", image: { media_type: "image/jpeg", data: "/9j/p" } },
    };
    await press(compose, "what is she asking?");
    compose.engine.answer("Whether Thursday works.");
    expect(answer(compose)?.seen).toEqual({
      mark: "eye",
      words: "Mail",
      label: "Atlas looked at Mail",
    });
  });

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

  it("each row, in the table's words, with a key only where allowing helps", async () => {
    expect((await row({ app: "1Password 8", picture: noImage("blocked_app") })).seen).toEqual({
      mark: "eye-off",
      words: "Atlas never looks at 1Password 8.",
      label: "Atlas never looks at 1Password 8.",
    });
    expect((await row({ app: "Firefox", picture: noImage("unchecked_browser") })).seen?.words).toBe(
      "Atlas never looks at Firefox.",
    );
    expect(
      (
        await row({
          app: "Google Chrome",
          page: { host: "accounts.google.com" },
          picture: noImage("blocked_app"),
        })
      ).seen?.words,
    ).toBe("Atlas never looks at accounts.google.com.");
    expect((await row({ app: "Safari", picture: noImage("private_window") })).seen?.words).toBe(
      "Atlas didn't look at a private window.",
    );
    expect((await row({ app: "Mail", picture: noImage("screen_recording_denied") })).seen).toEqual({
      mark: "eye-off",
      words: "Atlas couldn't see Mail.",
      label: "Atlas couldn't see Mail.",
      act: "screen-settings",
    });
    expect((await row({ picture: noImage("screen_recording_denied") })).seen?.words).toBe(
      "Atlas couldn't see your screen.",
    );
    expect((await row({ picture: noImage("no_window") }, false)).seen).toMatchObject({
      words: "Atlas can't read windows yet.",
      act: "typing-settings",
    });
    expect((await row({ picture: noImage("no_window") }, true)).seen).toEqual({
      mark: "eye-off",
      words: "No window was in front.",
      label: "No window was in front.",
    });
    expect((await row({ app: "Mail", picture: noImage("capture_failed") })).seen?.words).toBe(
      "The picture didn't take. Going by your words.",
    );
  });

  it("Allow opens its settings once and the capsule goes, fast", async () => {
    const { compose } = await row({ app: "Mail", picture: noImage("screen_recording_denied") });
    compose.controller.seenActPressed();
    compose.controller.seenActPressed();
    expect(compose.settingsOpened).toEqual(["screen-settings"]);
    expect(compose.capsule.view).toEqual({ kind: "hidden", closing: "fast" });
  });
});
