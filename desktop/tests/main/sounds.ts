// Sounds for press tests: a hiss, a voice, and the start tone as the mic hears it back.
import { START_TONE_HZ } from "../../src/shared/start-tone";

export const RATE = 16_000;
export const at = (ms: number) => Math.round((ms * RATE) / 1000);

/** A steady pseudo-random hiss, the same every run. */
export function hiss(length: number, rms: number): Float64Array {
  const out = new Float64Array(length);
  let seed = 7;
  for (let i = 0; i < length; i++) {
    seed = (seed * 1_103_515_245 + 12_345) % 2_147_483_648;
    out[i] = (seed / 2_147_483_648 - 0.5) * rms * Math.sqrt(12);
  }
  return out;
}

/** A voiced sound: a 140 Hz voice and its overtones, faded in and out. */
export function voice(ms: number, rms: number): Float64Array {
  const out = new Float64Array(at(ms));
  for (let i = 0; i < out.length; i++) {
    const t = i / RATE;
    let v = 0;
    for (let k = 1; k <= 20; k++) v += Math.sin(2 * Math.PI * 140 * k * t) / k;
    out[i] = v * Math.min(1, i / at(20), (out.length - i) / at(20));
  }
  const now = Math.sqrt(out.reduce((sum, v) => sum + v * v, 0) / out.length);
  return out.map((v) => (v * rms) / now);
}

/** The start tone as the capsule plays it: its two notes, the second 55 ms later, each fading
 * out over about 0.15 s. `overtones`: a speaker that distorts adds each note's 2nd and 3rd
 * harmonics, this many dB under it. */
function startTone(overtones?: number): Float64Array {
  const out = new Float64Array(at(220));
  const harmonics = overtones === undefined ? [1] : [1, 2, 3];
  START_TONE_HZ.forEach((hz, note) => {
    const from = at(55 * note);
    for (let i = 0; i < at(155); i++) {
      const t = i / RATE;
      const swell = Math.min(1, t / 0.006) * Math.exp((-6.9 * Math.max(0, t - 0.006)) / 0.15);
      const sound = harmonics.reduce(
        (sum, k) =>
          sum + (k === 1 ? 1 : 10 ** (-(overtones ?? 0) / 20)) * Math.sin(2 * Math.PI * hz * k * t),
        0,
      );
      out[from + i] = (out[from + i] ?? 0) + 0.06 * swell * sound;
    }
  });
  return out;
}

/** The start tone as the mic hears it through the echo cancelling, as measured in the container:
 * the tone's first `burstMs` (40-70 ms), then a residue about -62 dBFS fading out over a quarter
 * second. `echo`: the room's echo of the tone after the burst, its notes steady at `db` dBFS. */
export function toneEcho(
  into: Float64Array,
  fromMs: number,
  burstMs = 45,
  echo?: { ms: number; db: number },
): void {
  startTone()
    .slice(0, at(burstMs))
    .forEach((v, i) => (into[at(fromMs) + i] = (into[at(fromMs) + i] ?? 0) + v * 32_768));
  if (echo) {
    const rms = 32_768 * 10 ** (echo.db / 20);
    for (let i = 0; i < at(echo.ms); i++) {
      const to = at(fromMs + burstMs) + i;
      const t = to / RATE;
      const notes = START_TONE_HZ.reduce((sum, hz) => sum + Math.sin(2 * Math.PI * hz * t), 0);
      into[to] = (into[to] ?? 0) + rms * notes;
    }
  }
  const tail = hiss(at(250), 32_768 * 10 ** (-62 / 20));
  tail.forEach((v, i) => {
    const to = at(fromMs + 50) + i;
    into[to] = (into[to] ?? 0) + v * (1 - i / tail.length);
  });
}

/** The whole start tone as the mic hears it with no echo cancelling: as loud as it plays. */
export function wholeTone(into: Float64Array, fromMs: number, overtones?: number): void {
  startTone(overtones).forEach(
    (v, i) => (into[at(fromMs) + i] = (into[at(fromMs) + i] ?? 0) + v * 32_768),
  );
}

/** Vowels by their first three formants, in Hz. */
export const VOWELS = {
  a: [730, 1090, 2440],
  o: [570, 840, 2410],
  e: [530, 1840, 2480],
  u: [300, 870, 2240],
  i: [270, 2290, 3010],
} as const;

/** A spoken vowel: a voice at `f0` Hz shaped by its formants, faded in and out. At 132 Hz its 4th
 * and 6th overtones fall on the start tone's notes. */
export function vowel(
  formants: readonly number[],
  ms: number,
  rms: number,
  f0 = 132,
): Float64Array {
  let out = new Float64Array(at(ms));
  for (let i = 0; i < out.length; i += Math.round(RATE / f0)) out[i] = 1;
  for (const hz of formants) {
    const r = Math.exp((-Math.PI * 80) / RATE);
    const c = 2 * r * Math.cos((2 * Math.PI * hz) / RATE);
    const shaped = new Float64Array(out.length);
    out.forEach((v, i) => {
      shaped[i] = v + c * (shaped[i - 1] ?? 0) - r * r * (shaped[i - 2] ?? 0);
    });
    out = shaped;
  }
  out = out.map((v, i) => v * Math.min(1, i / at(20), (out.length - i) / at(20)));
  const now = Math.sqrt(energy(out) / out.length);
  return out.map((v) => (v * rms) / now);
}

/** "Okay" at `level` dBFS: a short first syllable, the stop of its /k/, then "kay". */
export function okay(level: number): Float64Array {
  const { o, e, i } = VOWELS;
  const parts = [vowel(o, 90, 1), new Float64Array(at(40)), vowel(e, 120, 1), vowel(i, 100, 1)];
  const out = new Float64Array(parts.reduce((length, part) => length + part.length, 0));
  let from = 0;
  for (const part of parts) {
    out.set(part, from);
    from += part.length;
  }
  const now = Math.sqrt(energy(out) / out.length);
  return out.map((v) => (v * 32_768 * 10 ** (level / 20)) / now);
}

/** A word as its vowels, one after another, at `rms` in all. */
export function word(sounds: readonly [readonly number[], number][], rms: number): Float64Array {
  const parts = sounds.map(([formants, ms]) => vowel(formants, ms, 1));
  const out = new Float64Array(parts.reduce((length, part) => length + part.length, 0));
  let from = 0;
  for (const part of parts) {
    out.set(part, from);
    from += part.length;
  }
  const now = Math.sqrt(energy(out) / out.length);
  return out.map((v) => (v * rms) / now);
}

export const pcm = (samples: ArrayLike<number>) =>
  Int16Array.from(samples, (v) => Math.max(-32_768, Math.min(32_767, Math.round(v))));
export const energy = (samples: ArrayLike<number>, from = 0, to = samples.length) => {
  let sum = 0;
  for (let i = from; i < to; i++) sum += (samples[i] ?? 0) ** 2;
  return sum;
};
export const dbfs = (samples: ArrayLike<number>) =>
  10 * Math.log10(energy(samples) / samples.length / 32_768 ** 2 + 1e-20);
