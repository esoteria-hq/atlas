// A tapped Dictate take, hands-free: when it ends itself for want of speech.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { at, energy, pcm, toneEcho, voice } from "./sounds";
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

  it("a hands-free take that hears no speech says it didn't catch anything", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    await vi.advanceTimersByTimeAsync(4_000);

    expect(take.capsule.views.at(-1)).toEqual({ kind: "notice", text: "Didn't catch that." });
    expect(take.clipboard.written).toEqual([]);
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

  it("a word that ends within a second of the tone doesn't keep the take open: the tone heard", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    toneHeard(take);
    take.voice.handlers?.onPartial("Full.", 700);
    take.sound(3_000, 0);
    await vi.advanceTimersByTimeAsync(4_000);

    expect(take.voice.cancelled).toBe(true);
    expect(take.takesEnded()).toBe(1);
    expect(take.clipboard.written).toEqual([]);
  });

  it("speech from the tone on with no pause keeps the take open", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    take.sound(3_500);
    take.voice.handlers?.onPartial("So about the renewal call on", 3_400);
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
    expect(take.takesEnded()).toBe(0);
  });

  it("a voice quieter than 2.5 times a noisy room keeps the take open", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    room(take, 1_000, 786);
    room(take, 1_500, 1_475);
    take.voice.handlers?.onPartial("So about the", 2_300);
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
  });

  it("words that arrive before 4 s stand its 4 s down, with no word on how far was heard", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    await vi.advanceTimersByTimeAsync(2_000);
    take.voice.handlers?.onPartial("Hi Sarah", 1_800);
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
  });

  it("a short word said just after the tone, then quiet, is kept", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    take.voice.handlers?.onPartial("Yes.", 1_200);
    take.sound(3_000, 0);
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
  });

  it("words from an engine that doesn't say when they end keep the take open", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    take.voice.handlers?.onPartial("Oh.");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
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
    take.voice.handlers?.onPartial("Full.", 700);
    for (let second = 0; second < 11; second += 1) {
      take.sound(1_000, 0);
      await vi.advanceTimersByTimeAsync(1_000);
    }
    expect(take.voice.cancelled).toBe(false);
    await vi.advanceTimersByTimeAsync(1_000);

    expect(take.voice.cancelled).toBe(true);
  });

  it("words past the tone keep listening however far the engine has heard", async () => {
    const take = await tapped();

    take.voice.handlers?.onHeard?.(1_000);
    take.voice.handlers?.onPartial("Hi Sarah.", 1_600);
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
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

describe("the start tone heard back in a Dictate take", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  /** `samples` from the mic, in its 50 ms chunks. */
  const hear = (take: ReturnType<typeof harness>, samples: Float64Array) => {
    const all = pcm(samples);
    for (let from = 0; from < all.length; from += at(50))
      take.controller.micEvent({
        takeId: "take-1",
        kind: "audio",
        pcm: all.slice(from, from + at(50)).buffer,
      });
  };
  const sent = (take: ReturnType<typeof harness>) => take.voice.audio.flat();
  const begun = async (latched: boolean) => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched });
    take.micLive();
    return take;
  };

  it("doesn't reach the engine: nothing said is what it hears", async () => {
    const take = await begun(true);
    const heard = new Float64Array(at(2_000));
    toneEcho(heard, 100);

    hear(take, heard);

    expect(sent(take)).toHaveLength(heard.length);
    expect(Math.max(...sent(take).map(Math.abs))).toBeLessThan(10);
  });

  it("a short word said over it reaches the engine", async () => {
    const take = await begun(true);
    const heard = new Float64Array(at(2_000));
    toneEcho(heard, 100);
    const word = voice(300, 32_768 * 10 ** (-24 / 20));
    word.forEach((v, i) => (heard[at(250) + i] += v));

    hear(take, heard);

    expect(energy(sent(take), at(250), at(550)) / energy(word)).toBeGreaterThan(0.8);
  });

  it("a press let go within the tone's moment still sends all it heard before asking for words", async () => {
    const take = await begun(false);
    let sentBeforeWords = 0;
    take.voice.final = async () => {
      sentBeforeWords = sent(take).length;
      return "Yes.";
    };
    const heard = new Float64Array(at(400));
    heard.set(voice(300, 32_768 * 10 ** (-24 / 20)), at(50));

    hear(take, heard);
    take.controller.handle({ kind: "finish" });
    await settle();

    expect(sentBeforeWords).toBe(heard.length);
    expect(take.helper.inserted).toEqual(["Yes."]);
  });
});
