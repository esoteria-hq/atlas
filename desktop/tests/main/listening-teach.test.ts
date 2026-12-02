// The gesture taught where it happens (FIX-SPEC-PILL P11): the first three presses that hear words
// carry it beside the wave; a tap that latched and heard nothing says how to speak, in the key's
// own caps, once a minute at most, with the cancel tone; nothing else is printed while listening.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Listening } from "../../src/main/listening";
import { DEFAULT_KEYS, keyHintOf } from "../../src/shared/keys";
import { FakeCapsule, FakeHelper, FakeVoice } from "./take-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);

function key(mode: "hold" | "tap" = "hold") {
  const helper = new FakeHelper();
  const capsule = new FakeCapsule();
  const voice = new FakeVoice();
  let taught = 0;
  let presses = 0;
  const listening = new Listening({
    helper,
    capsule,
    openVoice: voice.open,
    escape: { arm: () => undefined, disarm: () => undefined },
    onTakeEnded: () => undefined,
    newPressId: () => `press-${++presses}`,
    released: () => undefined,
    heard: async () => undefined,
    teach: {
      taught: () => taught,
      count: () => void (taught += 1),
      key: () => keyHintOf({ ...DEFAULT_KEYS, composeMode: mode }, "compose", "darwin"),
    },
  });
  /** One press that heard `words`, held or latched. */
  const press = async (words: string, latched = false) => {
    voice.final = async () => words;
    listening.handle({ kind: "prepare" });
    await settle();
    listening.handle({ kind: "begin", latched });
    const shown = capsule.views.at(-1);
    if (latched && !words) {
      await vi.advanceTimersByTimeAsync(4_000);
      return shown;
    }
    listening.handle({ kind: "finish" });
    await vi.advanceTimersByTimeAsync(600);
    return shown;
  };
  return { press, capsule, taught: () => taught };
}

describe("teaching the gesture", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("carries it on the first three presses that hear words, never the fourth", async () => {
    const compose = key();
    const shown = [];
    for (let i = 0; i < 4; i++) shown.push(await compose.press("reply yes"));
    expect(shown).toEqual([
      { kind: "listening", teach: "hold" },
      { kind: "listening", teach: "hold" },
      { kind: "listening", teach: "hold" },
      { kind: "listening" },
    ]);
    expect(compose.taught()).toBe(3);
  });

  it("says tap again for a key set to tap, and for a held key's press that latched", async () => {
    expect(await key("tap").press("reply yes")).toEqual({ kind: "listening", teach: "tap" });
    expect(await key("hold").press("reply yes", true)).toEqual({ kind: "listening", teach: "tap" });
  });

  it("a latched press that heard nothing says how to speak in the key's caps, once a minute", async () => {
    const compose = key();
    await compose.press("", true);
    const first = compose.capsule.views.at(-1);
    const firstCues = [...compose.capsule.cues];
    await compose.press("", true);
    const second = compose.capsule.views.at(-1);

    expect(first).toEqual({
      kind: "notice",
      text: "and speak",
      how: "Hold",
      caps: ["⌥", "Space"],
    });
    expect(firstCues).toEqual(["cancel"]);
    expect(second).toEqual({ kind: "hidden" });
    expect(compose.taught()).toBe(0);
  });
});
