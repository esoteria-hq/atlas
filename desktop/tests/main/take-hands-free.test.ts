// A tapped Dictate take, hands-free: when it ends itself for want of speech.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { at, energy, hiss, okay, pcm, toneEcho, voice, wholeTone } from "./sounds";
import { harness } from "./take-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);

/** A quiet room as a real mic gives it (about 0.006 RMS): 50 ms chunks that rise and fall a
 * little. */
const room = (take: ReturnType<typeof harness>, ms: number, level = 200) => {
  for (let from = 0; from < ms; from += 50) take.sound(50, from % 100 ? level * 1.25 : level * 0.8);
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

  it('a tapped press that hears only "Uh" ends at 4 s with nothing pasted', async () => {
    const take = harness();
    take.voice.final = async () => "Uh.";
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();
    take.voice.handlers?.onPartial("Uh.");

    await vi.advanceTimersByTimeAsync(4_000);

    expect(take.voice.cancelled).toBe(true);
    expect(take.capsule.views.at(-1)).toEqual({ kind: "notice", text: "Didn't catch that." });
    expect(take.clipboard.written).toEqual([]);
    expect(take.helper.inserted).toEqual([]);
  });

  it("words with a filler among them keep a tapped press open", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();
    take.voice.handlers?.onPartial("Uh, book a table");

    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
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

  it("speech from the tone on with no pause keeps the take open", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    take.sound(3_500);
    take.voice.handlers?.onPartial("So about the renewal call on");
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
    take.voice.handlers?.onPartial("So about the");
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
    take.voice.handlers?.onPartial("Hi Sarah");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
  });

  it("a short word said just after the tone, then quiet, is kept", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    take.voice.handlers?.onPartial("Yes.");
    take.sound(3_000, 0);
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

  it("words past the tone keep listening however far the engine has heard", async () => {
    const take = await tapped();

    take.voice.handlers?.onHeard?.(1_000);
    take.voice.handlers?.onPartial("Hi Sarah.");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
  });

  it("a sentence begun 4.3 s after the tone keeps the press open until its words come", async () => {
    const take = await tapped();
    room(take, 4_300);
    take.sound(400);

    take.voice.handlers?.onHeard?.(4_000);
    take.voice.handlers?.onHeard?.(4_500);
    expect(take.voice.cancelled).toBe(false);
    take.sound(1_000);
    take.voice.handlers?.onPartial("Please send the notes.");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
    expect(take.takesEnded()).toBe(0);
  });

  it("a sentence begun at 4 s keeps a press timed by the clock open too", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();
    room(take, 3_800);
    take.sound(200);

    await vi.advanceTimersByTimeAsync(4_100);
    expect(take.voice.cancelled).toBe(false);
    take.sound(500);
    take.voice.handlers?.onPartial("Please send the notes.");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
  });

  it("a steady loud room after one silent chunk still ends the press at 4 s", async () => {
    const take = await tapped();
    take.sound(50, 0);
    take.sound(4_500, 2_900);

    take.voice.handlers?.onHeard?.(4_000);

    expect(take.voice.cancelled).toBe(true);
  });

  it("a steady loud room after 1.3 s of digital silence still ends the press at 4 s", async () => {
    const take = await tapped();
    room(take, 1_300, 0);
    room(take, 3_200, 2_900);

    take.voice.handlers?.onHeard?.(4_000);

    expect(take.voice.cancelled).toBe(true);
  });

  it("a sentence begun 4.3 s in keeps the press open with an engine keeping up", async () => {
    const take = await tapped();
    room(take, 4_300);
    take.sound(50);

    take.voice.handlers?.onHeard?.(4_350);
    take.sound(50);
    take.sound(50);
    await vi.advanceTimersByTimeAsync(100);
    expect(take.voice.cancelled).toBe(false);
    take.sound(1_000);
    take.voice.handlers?.onPartial("Please send the notes.");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
  });

  it("a sentence begun 3.95 s after the tone keeps a press timed by the clock open", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();
    room(take, 3_950);
    take.sound(50);

    await vi.advanceTimersByTimeAsync(4_000);
    take.sound(50);
    take.sound(50);
    await vi.advanceTimersByTimeAsync(100);
    expect(take.voice.cancelled).toBe(false);
    take.sound(500);
    take.voice.handlers?.onPartial("Please send the notes.");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
  });

  it("flat soft speech from 2.5 s in a digitally silent room keeps the press open", async () => {
    const take = await tapped();
    room(take, 2_500, 0);
    room(take, 1_500, 250);

    take.voice.handlers?.onHeard?.(4_000);

    expect(take.voice.cancelled).toBe(false);
  });

  it("a steady noisy room still ends the press at 4 s", async () => {
    const take = await tapped();
    room(take, 4_500, 3_000);

    take.voice.handlers?.onHeard?.(4_000);

    expect(take.voice.cancelled).toBe(true);
  });

  it("once the voice stops and the engine heard past it with no words, the press ends", async () => {
    const take = await tapped();
    room(take, 4_300);
    take.sound(400);
    take.voice.handlers?.onHeard?.(4_000);
    room(take, 400);
    take.voice.handlers?.onHeard?.(5_000);

    await vi.advanceTimersByTimeAsync(1_000);

    expect(take.voice.cancelled).toBe(true);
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

describe("a sentence begun about 4 s after the tone with a pause in its first second", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const STARTS = [3_800, 3_900, 4_000, 4_100];
  const PAUSES = [400, 500];

  /** 500 ms of speech from `fromMs`, a `pauseMs` pause, then 1.5 s more, in a quiet room, sent in
   * the mic's 50 ms chunks as the clock goes. A local engine (`lookMs` after each second) says how
   * far it heard until a look hears 500 ms of the speech; Deepgram's words come 1.5 s in. */
  const speak = async (fromMs: number, pauseMs: number, lookMs?: number) => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();
    if (lookMs !== undefined) take.voice.handlers?.onHeard?.(0);
    const pauseFrom = fromMs + 500;
    const speaking = (t: number) =>
      t >= fromMs && (t < pauseFrom || t >= pauseFrom + pauseMs) && t < pauseFrom + pauseMs + 1_500;
    const wordsAt = Math.ceil((fromMs + 500) / 1_000) * 1_000;
    for (let t = 0; t < 9_000; t += 50) {
      take.sound(50, speaking(t) ? 3_000 : t % 100 ? 250 : 160);
      const now = t + 50;
      if (lookMs === undefined) {
        if (now === fromMs + 1_500) take.voice.handlers?.onPartial("Book a table for two.");
      } else if (now > lookMs && (now - lookMs) % 1_000 === 0) {
        const heard = now - lookMs;
        if (heard >= wordsAt) take.voice.handlers?.onPartial("Book a table for two.");
        else take.voice.handlers?.onHeard?.(heard);
      }
      await vi.advanceTimersByTimeAsync(50);
    }
    return take;
  };

  it.each(
    STARTS.flatMap((fromMs) =>
      PAUSES.flatMap((pauseMs) => [250, 500, 900].map((lookMs) => [fromMs, pauseMs, lookMs])),
    ),
  )(
    "from %i ms with a %i ms pause is kept by an engine on this computer looking %i ms late",
    async (fromMs, pauseMs, lookMs) => {
      const take = await speak(fromMs, pauseMs, lookMs);

      expect(take.voice.cancelled).toBe(false);
      expect(take.takesEnded()).toBe(0);
    },
  );

  it.each([3_800, 3_900].flatMap((fromMs) => PAUSES.map((pauseMs) => [fromMs, pauseMs])))(
    "from %i ms with a %i ms pause is kept on the clock",
    async (fromMs, pauseMs) => {
      const take = await speak(fromMs, pauseMs);

      expect(take.voice.cancelled).toBe(false);
      expect(take.takesEnded()).toBe(0);
    },
  );
});

describe("a sentence with no dip for its first 3.5 s, begun 4.3 s after the tone", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it.each([1_000, 1_500])(
    "is kept by a slow engine on this computer looking %i ms late",
    async (lookMs) => {
      const take = harness();
      take.controller.handle({ kind: "prepare" });
      await settle();
      take.controller.handle({ kind: "begin", latched: true });
      take.micLive();
      take.voice.handlers?.onHeard?.(0);
      for (let t = 0; t < 11_000; t += 50) {
        take.sound(50, t >= 4_300 && t < 7_800 ? 3_000 : t % 100 ? 250 : 160);
        const now = t + 50;
        if (now > lookMs && (now - lookMs) % 1_000 === 0) {
          const heard = now - lookMs;
          if (heard >= 7_000) take.voice.handlers?.onPartial("Send the signed contract to Daniel.");
          else take.voice.handlers?.onHeard?.(heard);
        }
        await vi.advanceTimersByTimeAsync(50);
      }

      expect(take.voice.cancelled).toBe(false);
      expect(take.takesEnded()).toBe(0);
    },
  );
});

describe("loud clicks every second or so with nobody speaking", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it.each([250, 500, 900])(
    "end the press by 6 s with an engine on this computer looking %i ms late",
    async (lookMs) => {
      const take = harness();
      take.controller.handle({ kind: "prepare" });
      await settle();
      take.controller.handle({ kind: "begin", latched: true });
      take.micLive();
      take.voice.handlers?.onHeard?.(0);
      for (let t = 0; t < 6_000; t += 50) {
        take.sound(50, t % 1_300 < 150 ? 6_000 : t % 100 ? 250 : 160);
        const now = t + 50;
        if (now > lookMs && (now - lookMs) % 1_000 === 0)
          take.voice.handlers?.onHeard?.(now - lookMs);
        await vi.advanceTimersByTimeAsync(50);
      }

      expect(take.voice.cancelled).toBe(true);
      expect(take.helper.inserted).toEqual([]);
    },
  );

  it("end the press by 6 s on the clock", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();
    for (let t = 0; t < 6_000; t += 50) {
      take.sound(50, t % 1_300 < 150 ? 6_000 : t % 100 ? 250 : 160);
      await vi.advanceTimersByTimeAsync(50);
    }

    expect(take.voice.cancelled).toBe(true);
  });
});

describe("a tapped press heard by an engine with a voice detector", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  /** A tapped press whose engine hears it on its own computer with a voice detector: how far it
   * says it has heard stops at any voice it hasn't made out, or that ended under a second ago. */
  const tapped = async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();
    take.voice.handlers?.onHeard?.(0, true);
    return take;
  };

  it("a loud room that dips every couple of seconds ends once the engine heard 4 s with no voice", async () => {
    const take = await tapped();
    for (let t = 0; t < 5_000; t += 50) take.sound(50, t % 2_000 < 1_500 ? 3_000 : 250);

    take.voice.handlers?.onHeard?.(4_000, true);

    expect(take.voice.cancelled).toBe(true);
    expect(take.capsule.views.at(-1)).toEqual({ kind: "notice", text: "Didn't catch that." });
  });

  it("a TV's speech-like sound with no voice in it ends the press once the engine heard 4 s", async () => {
    const take = await tapped();
    for (let t = 0; t < 5_000; t += 50) take.sound(50, t % 350 < 200 ? 3_000 : 400);

    take.voice.handlers?.onHeard?.(4_000, true);

    expect(take.voice.cancelled).toBe(true);
  });

  it("keeps listening while the engine hasn't heard 4 s past the tone, however loud or quiet", async () => {
    const take = await tapped();
    room(take, 4_300);
    take.voice.handlers?.onHeard?.(3_600, true);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(take.voice.cancelled).toBe(false);

    take.sound(1_000);
    take.voice.handlers?.onPartial("Please send the notes.");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
    expect(take.takesEnded()).toBe(0);
  });

  it("still ends 12 s after the tone with no words", async () => {
    const take = await tapped();
    take.voice.handlers?.onHeard?.(2_000, true);

    await vi.advanceTimersByTimeAsync(11_999);
    expect(take.voice.cancelled).toBe(false);
    await vi.advanceTimersByTimeAsync(1);

    expect(take.voice.cancelled).toBe(true);
    expect(take.capsule.views.at(-1)).toEqual({ kind: "notice", text: "Didn't catch that." });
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
  const begun = async (latched: boolean, echoCancelling = true) => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched });
    take.micLive(echoCancelling);
    return take;
  };

  it.each([95, 100, 105, 110, 115, 120])(
    'a soft "Okay" said with the tone from %i ms reaches an engine with a voice detector whole',
    async (fromMs) => {
      const take = await begun(true);
      take.voice.handlers?.onHeard?.(0, true);
      const heard = hiss(at(2_000), 32_768 * 10 ** (-60 / 20));
      toneEcho(heard, 100);
      const said = okay(-42);
      said.forEach((v, i) => (heard[at(fromMs) + i] = (heard[at(fromMs) + i] ?? 0) + v));

      hear(take, heard);

      expect(sent(take)).toEqual([...pcm(heard)]);
    },
  );

  it("goes on to an engine with a voice detector as the mic gives it, not held", async () => {
    const take = await begun(true);
    take.voice.handlers?.onHeard?.(0, true);
    const heard = new Float64Array(at(300));
    toneEcho(heard, 100);

    hear(take, heard);

    expect(sent(take)).toEqual([...pcm(heard)]);
  });

  it("with no echo cancelling, an engine with a voice detector still hears the tone's notes taken out", async () => {
    const take = await begun(true, false);
    take.voice.handlers?.onHeard?.(0, true);
    const heard = new Float64Array(at(2_000));
    wholeTone(heard, 30);

    hear(take, heard);

    expect(sent(take)).toHaveLength(heard.length);
    expect(energy(sent(take))).toBeLessThan(energy(heard) / 100);
  });

  it("with no echo cancelling, the whole tone doesn't reach the engine either", async () => {
    const take = await begun(true, false);
    const heard = new Float64Array(at(2_000));
    wholeTone(heard, 30);

    hear(take, heard);

    expect(sent(take)).toHaveLength(heard.length);
    expect(Math.max(...sent(take).map(Math.abs))).toBeLessThan(30);
  });

  it("logs the moment's early sounds by time and level, never the audio", async () => {
    const info = vi.spyOn(console, "info").mockImplementation(() => {});
    const take = await begun(true, false);
    const heard = new Float64Array(at(2_000));
    toneEcho(heard, 100);

    hear(take, heard);

    const lines = info.mock.calls.map((call) => call.join(" "));
    info.mockRestore();
    expect(lines).toContainEqual(expect.stringMatching(/start tone.*echo cancelling off/));
    expect(lines).toContainEqual(
      expect.stringMatching(/from 100 ms, \d+ ms long at -\d+ dBFS, faded/),
    );
  });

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
    word.forEach((v, i) => (heard[at(250) + i] = (heard[at(250) + i] ?? 0) + v));

    hear(take, heard);

    expect(energy(sent(take), at(250), at(550)) / energy(word)).toBeGreaterThan(0.75);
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

  it("a press let go while the tone is heard back sends none of it", async () => {
    const take = await begun(false);
    const heard = new Float64Array(at(300));
    toneEcho(heard, 100);

    hear(take, heard);
    take.controller.handle({ kind: "finish" });
    await settle();

    expect(sent(take)).toHaveLength(heard.length);
    expect(Math.max(...sent(take).map(Math.abs))).toBeLessThan(10);
  });
});
