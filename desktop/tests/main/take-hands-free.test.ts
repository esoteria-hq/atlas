// A tapped Dictate take, hands-free: when it ends itself for want of speech.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { harness } from "./take-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);

/** A quiet room as a real mic gives it (about 0.006 RMS): 50 ms chunks that rise and fall a
 * little. */
const room = (take: ReturnType<typeof harness>, ms: number, level = 200) => {
  for (let at = 0; at < ms; at += 50) take.sound(50, at % 100 ? level * 1.25 : level * 0.8);
};

/** The start tone as the mic hears it through the speakers: 0.4 s late, 0.2 s long, then its tail
 * at about -62 dBFS fading into a silent mic. */
const toneHeard = (take: ReturnType<typeof harness>) => {
  take.sound(400, 0);
  for (let at = 0; at < 200; at += 50) take.sound(50, 1500);
  for (let at = 0; at < 300; at += 50) take.sound(50, 26);
};

describe("a hands-free Dictate take", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("a hands-free take that hears no speech for 4 s cancels itself", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    await vi.advanceTimersByTimeAsync(4_000);

    expect(take.voice.cancelled).toBe(true);
    expect(take.takesEnded()).toBe(1);
  });

  it("a hands-free take's 4 s without speech count from its start tone, not the key", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    await vi.advanceTimersByTimeAsync(2_000);
    take.micLive();
    expect(take.capsule.cues).toEqual(["start"]);

    await vi.advanceTimersByTimeAsync(3_000);
    room(take, 1_200);
    take.sound(1_000);
    take.voice.handlers?.onPartial("Hi Sarah.");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
    expect(take.takesEnded()).toBe(0);
  });

  it("a hands-free take whose mic went live late still ends 4 s after its tone without speech", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    await vi.advanceTimersByTimeAsync(2_000);
    take.micLive();

    await vi.advanceTimersByTimeAsync(3_999);
    expect(take.voice.cancelled).toBe(false);
    await vi.advanceTimersByTimeAsync(1);

    expect(take.voice.cancelled).toBe(true);
    expect(take.takesEnded()).toBe(1);
  });

  it("a hands-free take that heard speech keeps listening", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    room(take, 1_200);
    take.sound(1_000);
    take.voice.handlers?.onPartial("So about the");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
    expect(take.takesEnded()).toBe(0);
  });

  it("a word heard while the mic gave nothing since the tone doesn't keep the take open", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    take.sound(1_000, 0);
    take.voice.handlers?.onPartial("Oh.");
    await vi.advanceTimersByTimeAsync(4_000);

    expect(take.voice.cancelled).toBe(true);
    expect(take.takesEnded()).toBe(1);
  });

  it("a word heard in a quiet room's noise doesn't keep the take open", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    room(take, 1_000);
    take.voice.handlers?.onPartial("Oh.");
    room(take, 2_000);
    await vi.advanceTimersByTimeAsync(4_000);

    expect(take.voice.cancelled).toBe(true);
    expect(take.takesEnded()).toBe(1);
  });

  it("speech from the tone on counts once a pause shows the room", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    take.sound(400);
    take.voice.handlers?.onPartial("Hi");
    room(take, 700);
    take.sound(500);
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
    expect(take.takesEnded()).toBe(0);
  });

  it("the start tone heard by the mic, then silence, with a word heard in it, ends the take", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    toneHeard(take);
    take.voice.handlers?.onPartial("Full.");
    take.sound(3_000, 0);
    await vi.advanceTimersByTimeAsync(4_000);

    expect(take.voice.cancelled).toBe(true);
    expect(take.takesEnded()).toBe(1);
  });

  it("the start tone heard in a quiet room, with a word heard in it, ends the take", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    room(take, 400);
    for (let at = 0; at < 250; at += 50) take.sound(50, 1500);
    room(take, 1_000);
    take.voice.handlers?.onPartial("Fool.");
    room(take, 2_000);
    await vi.advanceTimersByTimeAsync(4_000);

    expect(take.voice.cancelled).toBe(true);
  });

  it("a click louder than the room doesn't count as speech", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    room(take, 1_000);
    take.sound(100);
    take.voice.handlers?.onPartial("Oh.");
    room(take, 1_000);
    await vi.advanceTimersByTimeAsync(4_000);

    expect(take.voice.cancelled).toBe(true);
  });
});

describe("a hands-free Dictate take heard on the engine's own computer", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const tapped = async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();
    take.voice.handlers?.onHeard?.(0);
    return take;
  };

  it("keeps listening past 4 s while the engine hasn't yet heard 4 s past the tone", async () => {
    const take = await tapped();

    await vi.advanceTimersByTimeAsync(3_000);
    take.voice.handlers?.onHeard?.(1_000);
    await vi.advanceTimersByTimeAsync(2_400);
    room(take, 1_200);
    take.sound(1_000);
    take.voice.handlers?.onPartial("Hi Sarah.");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
    expect(take.takesEnded()).toBe(0);
  });

  it("ends once the engine has heard 4 s past the tone with no words", async () => {
    const take = await tapped();

    await vi.advanceTimersByTimeAsync(6_000);
    take.voice.handlers?.onHeard?.(3_000);
    expect(take.voice.cancelled).toBe(false);
    take.voice.handlers?.onHeard?.(4_000);

    expect(take.voice.cancelled).toBe(true);
    expect(take.takesEnded()).toBe(1);
  });

  it("a word heard in the start tone still ends 12 s after the tone", async () => {
    const take = await tapped();

    toneHeard(take);
    take.voice.handlers?.onPartial("Full.");
    for (let second = 0; second < 11; second += 1) {
      take.sound(1_000, 0);
      await vi.advanceTimersByTimeAsync(1_000);
    }
    expect(take.voice.cancelled).toBe(false);
    await vi.advanceTimersByTimeAsync(1_000);

    expect(take.voice.cancelled).toBe(true);
  });

  it("a word heard in a quiet room's noise still ends 12 s after the tone", async () => {
    const take = await tapped();

    room(take, 2_000);
    take.voice.handlers?.onPartial("Oh.");
    for (let second = 0; second < 11; second += 1) {
      room(take, 1_000);
      await vi.advanceTimersByTimeAsync(1_000);
    }
    expect(take.voice.cancelled).toBe(false);
    await vi.advanceTimersByTimeAsync(1_000);

    expect(take.voice.cancelled).toBe(true);
    expect(take.takesEnded()).toBe(1);
  });

  it("ends 12 s after the tone with no words however little the engine has heard", async () => {
    const take = await tapped();

    await vi.advanceTimersByTimeAsync(11_999);
    expect(take.voice.cancelled).toBe(false);
    await vi.advanceTimersByTimeAsync(1);

    expect(take.voice.cancelled).toBe(true);
    expect(take.takesEnded()).toBe(1);
  });
});
