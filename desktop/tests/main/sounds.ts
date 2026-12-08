// Sounds for press tests: a hiss, a voice, and the start tone as the mic hears it back.
import { CUE_TONES, renderCue } from "../../src/renderer/app/capsule/cue-spec";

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

/** The start tone as the mic hears it: a quiet residue after the echo cancelling, about -62 dBFS,
 * fading out over a quarter second. */
export function toneEcho(into: Float64Array, fromMs: number): void {
  const tone = renderCue(CUE_TONES.start, RATE);
  tone.forEach((v, i) => (into[at(fromMs) + i] += v * 32_768));
  const tail = hiss(at(250), 32_768 * 10 ** (-62 / 20));
  tail.forEach((v, i) => (into[at(fromMs + 50) + i] += v * (1 - i / tail.length)));
}

export const pcm = (samples: Float64Array) =>
  Int16Array.from(samples, (v) => Math.max(-32_768, Math.min(32_767, Math.round(v))));
export const energy = (samples: ArrayLike<number>, from = 0, to = samples.length) => {
  let sum = 0;
  for (let i = from; i < to; i++) sum += samples[i] * samples[i];
  return sum;
};
export const dbfs = (samples: ArrayLike<number>) =>
  10 * Math.log10(energy(samples) / samples.length / 32_768 ** 2 + 1e-20);
