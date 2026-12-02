// The sounds a press makes (old Atlas shared/cue-spec.ts, assist/controller.ts): the start tone
// once the mic is live and the press has begun (old Atlas ADR-2012), then one sound for how it
// ended: the text typed or the answer shown, the text left on the clipboard, a cancel, a refusal.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { composeHarness } from "./compose-harness";
import { harness } from "./take-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);

describe("a Dictate take's sounds", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("the start tone waits for both the live mic and the begun take, then typing sounds done", async () => {
    const take = harness();
    take.voice.final = async () => "Hi Sarah.";
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.micLive();
    const beforeBegin = [...take.capsule.cues];

    take.controller.handle({ kind: "begin", latched: false });
    take.micLive();
    take.controller.handle({ kind: "finish" });
    await settle();

    expect(beforeBegin).toEqual([]);
    expect(take.capsule.cues).toEqual(["start", "success"]);
  });

  it("a press spoiled before it began makes no sound; a mic that never went live no start tone", async () => {
    const spoiled = harness();
    spoiled.controller.handle({ kind: "prepare" });
    await settle();
    spoiled.micLive();
    spoiled.controller.handle({ kind: "abandon" });

    const silentMic = harness();
    silentMic.controller.handle({ kind: "prepare" });
    await settle();
    silentMic.controller.handle({ kind: "begin", latched: false });
    silentMic.controller.cancel();

    expect(spoiled.capsule.cues).toEqual([]);
    expect(silentMic.capsule.cues).toEqual(["cancel"]);
  });

  it("text left on the clipboard, nothing heard and a refusal each have their sound", async () => {
    const moved = harness();
    moved.helper.apps = ["Mail", "Slack"];
    moved.voice.final = async () => "Meeting moved.";
    moved.controller.handle({ kind: "prepare" });
    await settle();
    moved.controller.handle({ kind: "begin", latched: false });
    moved.controller.handle({ kind: "finish" });
    await settle();

    const empty = harness();
    empty.voice.final = async () => " ";
    empty.controller.handle({ kind: "prepare" });
    await settle();
    empty.controller.handle({ kind: "begin", latched: false });
    empty.controller.handle({ kind: "finish" });
    await settle();

    const secure = harness();
    secure.helper.secureInput = true;
    secure.controller.handle({ kind: "prepare" });
    await settle();

    expect(moved.capsule.cues).toEqual(["clipboard"]);
    expect(empty.capsule.cues).toEqual(["cancel"]);
    expect(secure.capsule.cues).toEqual(["error"]);
  });
});

describe("a Compose press's sounds", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  async function asked(compose: ReturnType<typeof composeHarness>, words: string) {
    compose.voice.final = async () => words;
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.micEvent({ takeId: "press-1", kind: "live" });
    compose.controller.handle({ kind: "finish" });
    await settle();
  }

  it("the answer arriving sounds done, and Tab typing it in sounds done again", async () => {
    const compose = composeHarness();
    await asked(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");
    compose.tab.press();
    await settle();

    expect(compose.capsule.cues).toEqual(["start", "success", "success"]);
  });

  it("stopping Atlas sounds a cancel; a run that failed, a refusal", async () => {
    const stopped = composeHarness();
    await asked(stopped, "summarise this");
    stopped.escape.press();
    stopped.engine.answer("", "interrupted");

    const failed = composeHarness();
    await asked(failed, "summarise this");
    failed.engine.answer("", "error");

    expect(stopped.capsule.cues).toEqual(["start", "cancel"]);
    expect(failed.capsule.cues).toEqual(["start", "error"]);
  });
});

describe("a Dictate take's words", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("never show in the capsule: it listens without the rep's words on it", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });

    take.voice.handlers?.onPartial("Hi Sarah, see");

    expect(take.capsule.views).toEqual([{ kind: "listening" }]);
  });
});
