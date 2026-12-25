// The start tone taken back out of the moment after it plays, and a voice over it kept.
import { describe, expect, it } from "vitest";
import { TONE_ECHO_MS, withoutToneEcho } from "../../src/main/tone-echo";
import {
  VOWELS,
  at,
  dbfs,
  energy,
  hiss,
  pcm,
  toneEcho,
  voice,
  vowel,
  wholeTone,
  word,
} from "./sounds";

const window = () => new Float64Array(at(TONE_ECHO_MS));
const KEPT = 0.9;
const { a, o, e, u, i } = VOWELS;
const db = (level: number) => 32_768 * 10 ** (level / 20);
/** "So": its /s/, then the vowel. */
const so = () => {
  const out = new Float64Array(at(370));
  out.set(hiss(at(120), db(-36)));
  out.set(vowel(o, 250, db(-24)), at(120));
  return out;
};
const WORDS = {
  OK: word(
    [
      [o, 150],
      [e, 200],
    ],
    32_768 * 10 ** (-24 / 20),
  ),
  "Not now": word(
    [
      [a, 180],
      [a, 120],
      [u, 120],
    ],
    32_768 * 10 ** (-24 / 20),
  ),
  "Call mom": word(
    [
      [o, 200],
      [a, 180],
    ],
    32_768 * 10 ** (-24 / 20),
  ),
  So: so(),
  Hi: word(
    [
      [a, 150],
      [i, 150],
    ],
    32_768 * 10 ** (-24 / 20),
  ),
};
/** "Okay": a short first syllable, the stop of its /k/, then "kay". */
const okay = (level: number) => {
  const parts = [vowel(o, 90, 1), new Float64Array(at(40)), vowel(e, 120, 1), vowel(i, 100, 1)];
  const out = new Float64Array(parts.reduce((length, part) => length + part.length, 0));
  let from = 0;
  for (const part of parts) {
    out.set(part, from);
    from += part.length;
  }
  const now = Math.sqrt(energy(out) / out.length);
  return out.map((v) => (v * db(level)) / now);
};
const over = (heard: Float64Array, said: Float64Array, fromMs: number) =>
  said.forEach((v, n) => (heard[at(fromMs) + n] = (heard[at(fromMs) + n] ?? 0) + v));

describe("the start tone's echo", () => {
  it("the tone heard back with nothing said comes out silent", () => {
    const heard = window();
    toneEcho(heard, 100);

    expect(dbfs(pcm(heard))).toBeGreaterThan(-50);
    expect(dbfs(withoutToneEcho(pcm(heard)))).toBeLessThan(-75);
  });

  it("the longest burst of it measured, 70 ms, comes out silent", () => {
    const heard = window();
    toneEcho(heard, 120, 70);

    expect(dbfs(withoutToneEcho(pcm(heard)))).toBeLessThan(-75);
  });

  it.each(
    [60, 65, 70].flatMap((burstMs) =>
      [undefined, -40, -48].map((echoDb) => [burstMs, echoDb] as const),
    ),
  )(
    "a %i ms burst (room echo at %s dBFS) comes out silent wherever it starts in a frame",
    (burstMs, echoDb) => {
      const starts = Array.from({ length: 11 }, (_, n) => 100 + n);
      const heardAt = starts.filter((fromMs) => {
        const heard = window();
        toneEcho(heard, fromMs, burstMs, echoDb === undefined ? undefined : { ms: 60, db: echoDb });
        return dbfs(withoutToneEcho(pcm(heard))) >= -75;
      });

      expect(heardAt).toEqual([]);
    },
  );

  it("the whole tone in a room just under the floor comes out silent", () => {
    const heard = hiss(at(TONE_ECHO_MS), db(-55));
    wholeTone(heard, 60);

    expect(dbfs(withoutToneEcho(pcm(heard)).slice(0, at(400)))).toBeLessThan(-70);
  });

  it("a 100 ms burst and the room's echo of it come out silent", () => {
    const heard = window();
    toneEcho(heard, 100, 100, { ms: 60, db: -48 });

    expect(dbfs(withoutToneEcho(pcm(heard)))).toBeLessThan(-75);
  });

  it("the whole tone, while the echo cancelling hasn't caught up, comes out silent", () => {
    const heard = window();
    wholeTone(heard, 60);

    expect(dbfs(pcm(heard).slice(0, at(300)))).toBeGreaterThan(-40);
    expect(dbfs(withoutToneEcho(pcm(heard)))).toBeLessThan(-70);
  });

  it("keeps clear speech intact when the microphone hears no chime and has no echo cancellation", () => {
    const heard = window();
    heard.set(vowel(a, 380, db(-22), 175), at(80));
    const input = pcm(heard);
    const kept = withoutToneEcho(input, { echoCancelling: false });
    expect(kept.slice(at(130), at(410))).toEqual(input.slice(at(130), at(410)));
  });

  it("keeps speech after a delayed chime while suppressing its two notes", () => {
    const heard = window();
    wholeTone(heard, 460);
    const said = vowel(a, 300, db(-26), 175);
    heard.set(said, at(850));
    const kept = withoutToneEcho(pcm(heard), { echoCancelling: false });
    // The late note has a brief attack. Measure the drop across the whole
    // sound and the absolute level once the filters have settled.
    const input = pcm(heard).slice(at(460), at(730));
    expect(dbfs(kept.slice(at(490), at(730)))).toBeLessThan(-70);
    expect(dbfs(kept.slice(at(460), at(730)))).toBeLessThan(dbfs(input) - 20);
    expect(dbfs(kept.slice(at(560), at(730)))).toBeLessThan(-70);
    expect(energy(kept, at(850), at(1150)) / energy(said)).toBeGreaterThan(KEPT);
  });

  it("the whole tone with no echo cancelling comes out silent", () => {
    const heard = window();
    wholeTone(heard, 30);

    expect(dbfs(withoutToneEcho(pcm(heard), { echoCancelling: false }))).toBeLessThan(-70);
  });

  it.each(Object.entries(WORDS))(
    "with no echo cancelling, a word said over the whole tone (%s) still gets through",
    (_, said) => {
      const heard = window();
      wholeTone(heard, 30);
      over(heard, said, 300);

      const kept = withoutToneEcho(pcm(heard), { echoCancelling: false });

      expect(energy(kept, at(300), at(300) + said.length) / energy(said)).toBeGreaterThan(0.15);
      expect(dbfs(kept.slice(0, at(250)))).toBeLessThan(-70);
    },
  );

  it("a press let go inside the burst sends none of it", () => {
    const heard = new Float64Array(at(140));
    toneEcho(heard, 100);

    expect(dbfs(withoutToneEcho(pcm(heard), { endsTake: true }))).toBeLessThan(-75);
  });

  it("says when each early sound started, how long and loud it was, and whether it was kept", () => {
    const heard = window();
    toneEcho(heard, 100);
    over(heard, vowel(a, 300, db(-24)), 300);
    const told: unknown[] = [];

    withoutToneEcho(pcm(heard), { heard: (sounds) => told.push(...sounds) });

    expect(told).toEqual([
      expect.objectContaining({ fromMs: 100, kept: false }),
      expect.objectContaining({ fromMs: 300, kept: true }),
    ]);
    expect(told[0]).toMatchObject({ ms: expect.any(Number), dbfs: expect.any(Number) });
  });

  it("a soft speaker's quiet /s/ before their vowel is kept", () => {
    const heard = window();
    const s = hiss(at(100), db(-55));
    heard.set(s, at(500));
    heard.set(vowel(o, 200, db(-42)), at(600));

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, at(500), at(600)) / energy(s)).toBeGreaterThan(0.9);
  });

  it("a soft /s/ just before a vowel in the tone's moment is kept", () => {
    const heard = window();
    const s = hiss(at(100), db(-55));
    heard.set(s, at(280));
    heard.set(vowel(o, 200, db(-42)), at(380));

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, at(290), at(380)) / energy(s, at(10))).toBeGreaterThan(0.85);
  });

  it.each(
    [200, 203, 300, 306, 350, 357].flatMap((fromMs) => [-30, -42].map((level) => [fromMs, level])),
  )('"okay" from %i ms at %i dBFS keeps its short first syllable', (fromMs, level) => {
    const heard = window();
    toneEcho(heard, 100);
    const said = okay(level);
    over(heard, said, fromMs);

    const kept = withoutToneEcho(pcm(heard));

    const first = at(fromMs) + at(90);
    expect(energy(kept, at(fromMs), first) / energy(said, 0, at(90))).toBeGreaterThan(0.9);
    expect(energy(kept, at(fromMs), at(fromMs) + said.length) / energy(said)).toBeGreaterThan(0.9);
  });

  it.each([200, 203, 300, 306, 350, 357])(
    'a soft "okay" (-48 dBFS) from %i ms loses at most its first syllable',
    (fromMs) => {
      const heard = window();
      toneEcho(heard, 100);
      const said = okay(-48);
      over(heard, said, fromMs);

      const kept = withoutToneEcho(pcm(heard));

      const kay = at(90 + 40);
      expect(
        energy(kept, at(fromMs) + kay, at(fromMs) + said.length) / energy(said, kay),
      ).toBeGreaterThan(0.9);
    },
  );

  it.each([200, 203, 250, 306, 350, 357])(
    '"okay" at -42 dBFS in a -60 dBFS room from %i ms keeps its first syllable',
    (fromMs) => {
      const heard = hiss(at(TONE_ECHO_MS), db(-60));
      toneEcho(heard, 100);
      const said = okay(-42);
      over(heard, said, fromMs);

      const kept = withoutToneEcho(pcm(heard));

      const first = at(fromMs) + at(90);
      expect(energy(kept, at(fromMs), first) / energy(said, 0, at(90))).toBeGreaterThan(0.9);
    },
  );

  it("the whole tone from a speaker that distorts it comes out silent", () => {
    const heard = window();
    wholeTone(heard, 60, 12);

    expect(dbfs(withoutToneEcho(pcm(heard)))).toBeLessThan(-70);
  });

  it("a short loud sound taken for the tone leaves the soft speech after it", () => {
    const heard = window();
    heard.set(vowel(a, 60, db(-20)), at(350));
    const soft = vowel(o, 420, db(-48));
    heard.set(soft, at(410));

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, at(450), at(830)) / energy(soft, at(40))).toBeGreaterThan(0.9);
  });

  it("with no echo cancelling, the whole tone arriving half a second late comes out silent", () => {
    const heard = window();
    wholeTone(heard, 500);

    const kept = withoutToneEcho(pcm(heard), { echoCancelling: false });

    expect(dbfs(kept.slice(at(600), at(800)))).toBeLessThan(-70);
  });

  it("a lone click where the tone comes back comes out silent", () => {
    const heard = window();
    heard.set(hiss(at(40), 32_768 * 10 ** (-30 / 20)), at(300));

    expect(dbfs(withoutToneEcho(pcm(heard)))).toBeLessThan(-75);
  });

  it("a short word said over the tone's echo is kept", () => {
    const heard = window();
    toneEcho(heard, 100);
    const said = voice(300, 32_768 * 10 ** (-24 / 20));
    said.forEach((v, i) => (heard[at(250) + i] = (heard[at(250) + i] ?? 0) + v));

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, at(250), at(550)) / energy(said)).toBeGreaterThan(KEPT);
  });

  it.each(Object.entries(WORDS))("an open-vowel word said over it (%s) is kept", (_, said) => {
    const heard = window();
    toneEcho(heard, 100);
    said.forEach((v, i) => (heard[at(250) + i] = (heard[at(250) + i] ?? 0) + v));

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, at(250), at(250) + said.length) / energy(said)).toBeGreaterThan(KEPT);
  });

  it("a soft voice in a quiet room is kept", () => {
    const heard = window();
    const said = vowel(o, 200, 32_768 * 10 ** (-42 / 20));
    heard.set(said, at(600));

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, at(600), at(800)) / energy(said)).toBeGreaterThan(KEPT);
  });

  it("a short syllable on its own is kept", () => {
    const heard = window();
    const said = vowel(a, 65, 32_768 * 10 ** (-26 / 20));
    heard.set(said, at(600));

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, at(600), at(665)) / energy(said)).toBeGreaterThan(0.8);
  });

  it("goes on into the audio after it with no jump: its last samples are the mic's own", () => {
    const said = vowel(a, TONE_ECHO_MS, 32_768 * 10 ** (-24 / 20));
    const raw = pcm(said);
    const peak = Math.max(...raw.map(Math.abs));

    const kept = withoutToneEcho(raw);

    const end = Array.from({ length: at(1) }, (_, back) => raw.length - 1 - back);
    expect(Math.max(...end.map((i) => Math.abs((kept[i] ?? 0) - (raw[i] ?? 0))))).toBeLessThan(
      peak / 100,
    );
  });

  it("a noisy room is kept whole, the tone in it no matter", () => {
    const heard = hiss(at(TONE_ECHO_MS), 32_768 * 10 ** (-32 / 20));
    toneEcho(heard, 100);

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept) / energy(heard)).toBeGreaterThan(0.85);
  });

  it("a sound that goes on past the moment is kept however little of it falls inside", () => {
    const heard = window();
    const onset = voice(40, 32_768 * 10 ** (-24 / 20)).slice(0, at(30));
    heard.set(onset, heard.length - onset.length);

    const kept = withoutToneEcho(pcm(heard));

    expect(energy(kept, heard.length - onset.length) / energy(onset)).toBeGreaterThan(0.7);
  });
});
