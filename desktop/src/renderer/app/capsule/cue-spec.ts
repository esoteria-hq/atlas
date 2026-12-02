// The shape of Atlas's sounds (old Atlas apps/desktop/src/shared/cue-spec.ts): two notes a fifth
// apart, rising when a press opens and falling when it closes; nothing here plays them.
import type { CueKind } from "../../../preload/bridge";

export interface CuePartial {
  /** Hz. */
  freq: number;
  /** Seconds from the top of the cue. */
  at: number;
  /** Seconds, attack and decay; silent after. */
  dur: number;
  /** Peak, 0..1. Low on purpose: a cue that fires on every press must never grate. */
  gain: number;
}

/** Long enough that the speaker is never asked to step (a click), short enough to feel at once. */
const ATTACK_S = 0.006;
/** e^-6.9 ≈ 0.001: each partial is 60 dB down exactly at the end of its duration. */
const DECAY_K = 6.9;
const FIFTH = 1.5;
const ROOT = 528;
/** Under ~40 ms two notes read as a chord; much over 70 ms as two events. */
const SPREAD_S = 0.055;

const rise = (root: number, gain: number): CuePartial[] => [
  { freq: root, at: 0, dur: 0.15, gain },
  { freq: root * FIFTH, at: SPREAD_S, dur: 0.16, gain: gain * 0.85 },
];

/** The same two notes the other way round, so open and close stay mirrors. */
const fall = (root: number, gain: number): CuePartial[] => [
  { freq: root * FIFTH, at: 0, dur: 0.14, gain: gain * 0.85 },
  { freq: root, at: SPREAD_S, dur: 0.17, gain },
];

export const CUE_TONES: Record<CueKind, CuePartial[]> = {
  start: rise(ROOT, 0.06),
  success: fall(ROOT, 0.055),
  /** A close with nothing delivered: the same fall an octave down, quieter. */
  cancel: fall(ROOT / 2, 0.038),
  /** Not delivered where the rep looked, but on the clipboard: still going, so it rises. */
  clipboard: rise(ROOT * 0.75, 0.05),
  /** A meeting's recording stopped (old Atlas's `recording-stopped`): the close a touch louder. */
  "recording-stopped": fall(ROOT, 0.06),
  /** A refusal: the one cue that is not a fifth, two notes a semitone apart, together. */
  error: [
    { freq: 320, at: 0, dur: 0.26, gain: 0.05 },
    { freq: 302, at: 0, dur: 0.26, gain: 0.045 },
  ],
};

function partialAt(partial: CuePartial, t: number): number {
  const local = t - partial.at;
  if (local < 0 || local > partial.dur) return 0;
  const envelope =
    local < ATTACK_S
      ? local / ATTACK_S
      : Math.exp((-DECAY_K * (local - ATTACK_S)) / Math.max(1e-6, partial.dur - ATTACK_S));
  return partial.gain * envelope * Math.sin(2 * Math.PI * partial.freq * local);
}

/** The cue as mono samples in -1..1 at `sampleRate`, plus 10 ms of silence so no tail clips. */
export function renderCue(partials: readonly CuePartial[], sampleRate: number): Float32Array {
  const seconds = partials.reduce((most, p) => Math.max(most, p.at + p.dur), 0) + 0.01;
  const samples = new Float32Array(Math.max(1, Math.ceil(seconds * sampleRate)));
  for (let i = 0; i < samples.length; i++) {
    const t = i / sampleRate;
    const value = partials.reduce((sum, partial) => sum + partialAt(partial, t), 0);
    samples[i] = Math.max(-1, Math.min(1, value));
  }
  return samples;
}
