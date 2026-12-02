// The bead (FIX-SPEC-PILL P2): a key bound to a chord with a real key answers in one frame, the
// capsule's closed bead shown before the press-time checks come back; a refusal replaces it with
// its notice, a press spoiled before it began fades it with no sound; a modifier-only key, a mouse
// button and fn show nothing until the press begins.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Listening } from "../../src/main/listening";
import { beadAtKeyDown, DEFAULT_KEYS } from "../../src/shared/keys";
import { FakeCapsule, FakeHelper, FakeVoice } from "./take-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);

function press({ bead, refusal = null }: { bead: boolean; refusal?: string | null }) {
  const helper = new FakeHelper();
  let release: () => void = () => undefined;
  helper.slow = new Promise<void>((resolve) => (release = resolve));
  const capsule = new FakeCapsule();
  let pressed = 0;
  const voice = new FakeVoice();
  const listening = new Listening({
    helper,
    capsule: { ...capsule, pressed: () => void (pressed += 1) },
    openVoice: voice.open,
    escape: { arm: () => undefined, disarm: () => undefined },
    onTakeEnded: () => undefined,
    newPressId: () => "press-1",
    released: () => undefined,
    heard: async () => undefined,
    refusal: () => (refusal ? { text: refusal } : null),
    beadAtKeyDown: () => bead,
  });
  return { listening, capsule, checksBack: release, pressed: () => pressed };
}

describe("the bead", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("shows at key-down, before the press-time checks resolve, then unfurls at begin", async () => {
    const take = press({ bead: true });
    take.listening.handle({ kind: "prepare" });
    expect(take.capsule.views).toEqual([{ kind: "listening", bead: true }]);
    expect(take.pressed()).toBe(1);
    take.checksBack();
    await settle();
    take.listening.handle({ kind: "begin", latched: false });
    expect(take.capsule.views.at(-1)).toEqual({ kind: "listening" });
  });

  it("is replaced by the refusal's notice, with the error tone", async () => {
    const take = press({ bead: true, refusal: "Atlas is signed out." });
    take.listening.handle({ kind: "prepare" });
    take.checksBack();
    await settle();
    expect(take.capsule.views).toEqual([
      { kind: "listening", bead: true },
      { kind: "notice", text: "Atlas is signed out." },
    ]);
    expect(take.capsule.cues).toEqual(["error"]);
  });

  it("fades with no exit and no sound when the press is spoiled before it began", async () => {
    const take = press({ bead: true });
    take.listening.handle({ kind: "prepare" });
    take.checksBack();
    await settle();
    take.listening.handle({ kind: "abandon" });
    expect(take.capsule.views).toEqual([
      { kind: "listening", bead: true },
      { kind: "hidden", closing: false },
    ]);
    expect(take.capsule.cues).toEqual([]);
  });

  it("shows nothing before begin when the key's binding doesn't take a bead", async () => {
    const take = press({ bead: false });
    take.listening.handle({ kind: "prepare" });
    take.checksBack();
    await settle();
    expect(take.capsule.views).toEqual([]);
    take.listening.handle({ kind: "begin", latched: false });
    expect(take.capsule.views).toEqual([{ kind: "listening" }]);
  });

  it("is taken by a chord with a real key only: never fn, a modifier-only key or a mouse button", () => {
    expect(beadAtKeyDown(DEFAULT_KEYS.compose)).toBe(true);
    expect(beadAtKeyDown({ code: "KeyK", keycode: 40, modifiers: ["control", "option"] })).toBe(
      true,
    );
    expect(beadAtKeyDown("fn")).toBe(false);
    expect(beadAtKeyDown({ kind: "modifiers", modifiers: ["option_right"] })).toBe(false);
    expect(beadAtKeyDown({ kind: "mouse", button: 4, modifiers: [] })).toBe(false);
  });
});
