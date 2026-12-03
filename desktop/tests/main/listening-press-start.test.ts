// A press's first moments (V15): the capsule goes to the display of the window the user works in,
// as the helper says where it is at key-down, and the bead's timing starts at the key itself.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { type GestureAction, KeyGesture } from "../../src/main/hotkeys";
import { routeKeyEvent } from "../../src/main/keys";
import { type Front, Listening } from "../../src/main/listening";
import { FakeCapsule, FakeVoice } from "./take-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);
const ON_THE_EXTERNAL_DISPLAY = { x: 1600, y: 120, width: 900, height: 700 };

function press(front: Front, refusal: string | null = null) {
  const capsule = new FakeCapsule();
  const windows: unknown[] = [];
  const pressedAt: (number | undefined)[] = [];
  const said: string[] = [];
  const voice = new FakeVoice();
  const listening = new Listening({
    helper: {
      secureInputOn: async () => false,
      frontmost: async () => front,
    },
    refusal: () => (refusal ? { text: refusal } : null),
    capsule: {
      ...capsule,
      frontWindow: (window) => void windows.push(window),
      pressed: (at) => void pressedAt.push(at),
      announce: (words) => void said.push(words),
    },
    openVoice: voice.open,
    escape: { arm: () => undefined, disarm: () => undefined },
    onTakeEnded: () => undefined,
    newPressId: () => "press-1",
    released: () => undefined,
    heard: async () => undefined,
    beadAtKeyDown: () => true,
  });
  return { listening, capsule, voice, windows, pressedAt, said };
}

describe("a press's first moments", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("tells the capsule where the front window is once the helper says, and hears in its app", async () => {
    const take = press({ app: "Mail", window: ON_THE_EXTERNAL_DISPLAY });
    take.listening.handle({ kind: "prepare" });
    expect(take.windows).toEqual([]);
    await settle();
    expect(take.windows).toEqual([ON_THE_EXTERNAL_DISPLAY]);
    take.listening.handle({ kind: "begin", latched: false });
    expect(take.voice.starts).toEqual([{ takeId: "press-1", app: "Mail" }]);
  });

  it("tells it nothing when the helper can't say where the window is", async () => {
    const take = press({ app: "Finder" });
    take.listening.handle({ kind: "prepare" });
    await settle();
    expect(take.windows).toEqual([]);
  });

  it("starts the bead's timing when the key went down, else when main heard it", () => {
    const keyed = press({ app: "Mail" });
    keyed.listening.handle({ kind: "prepare", at: 1234.5 });
    expect(keyed.pressedAt).toEqual([1234.5]);
    const unkeyed = press({ app: "Mail" });
    unkeyed.listening.handle({ kind: "prepare" });
    expect(unkeyed.pressedAt).toEqual([undefined]);
  });

  it("says Listening once, for a screen reader, as the press starts listening with its tone", async () => {
    const take = press({ app: "Mail" });
    take.listening.handle({ kind: "prepare" });
    await settle();
    take.listening.handle({ kind: "begin", latched: false });
    expect(take.said).toEqual([]);
    take.listening.micEvent({ kind: "live", takeId: "press-1" });
    expect(take.said).toEqual(["Listening"]);
    expect(take.capsule.cues).toEqual(["start"]);
    take.listening.micEvent({ kind: "live", takeId: "press-1" });
    expect(take.said).toEqual(["Listening"]);
  });

  it("says nothing for a press refused or spoiled before it listened", async () => {
    const refused = press({ app: "Mail" }, "Atlas is signed out.");
    refused.listening.handle({ kind: "prepare" });
    await settle();
    refused.listening.micEvent({ kind: "live", takeId: "press-1" });
    expect(refused.said).toEqual([]);

    const spoiled = press({ app: "Mail" });
    spoiled.listening.handle({ kind: "prepare" });
    await settle();
    spoiled.listening.micEvent({ kind: "live", takeId: "press-1" });
    spoiled.listening.handle({ kind: "abandon" });
    expect(spoiled.said).toEqual([]);
  });

  it("routes a key's own time, placed on main's clock, to its gesture", () => {
    const actions: GestureAction[] = [];
    const compose = new KeyGesture("compose", (action) => actions.push(action));
    const dictate = new KeyGesture("dictate", () => undefined);
    const clock = { keyTime: (atNs: number) => atNs / 1e6 + 7 };
    routeKeyEvent(
      { event: "compose.down", atNs: 600_000_000 },
      { compose, dictate, click: () => undefined },
      null,
      clock,
    );
    routeKeyEvent(
      { event: "compose.up", clean: false },
      { compose, dictate, click: () => undefined },
      null,
      clock,
    );
    expect(actions).toEqual([{ kind: "prepare", at: 607 }, { kind: "abandon" }]);
  });
});
