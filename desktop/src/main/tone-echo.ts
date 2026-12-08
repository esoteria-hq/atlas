// The start tone as the mic hears it back through the speakers, taken out before the speech engine
// hears it. Left in, the engine heard it as a word ("Full.", "Sure.") in about half of the
// verifier's presses: a tapped press that heard nothing stayed open, and a double tap pasted it.
import { START_TONE_HZ } from "../shared/start-tone";

/** How long after the tone plays the mic may still give it back: the tone (0.2 s), up to half a
 * second late, and a margin. */
export const TONE_ECHO_MS = 1_200;

const RATE = 16_000;
const FRAME = RATE / 100;
/** Measured in the container: the echo cancelling lets the tone's first 40-50 ms through, then a
 * residue about -62 dBFS for a quarter second. A soft voice is louder than this, a room's hiss
 * longer than a click. */
const FLOOR = 32_768 * 10 ** (-45 / 20);
const SHORTEST_FRAMES = 8;
const GAP_FRAMES = 3;
const FADE = RATE / 200;
/** Wide enough to take the tone's notes, narrow enough to leave a voice over them. */
const NOTCH_Q = 3;

/** `pcm`, the mic's first `TONE_ECHO_MS` after the tone (16 kHz PCM16), with the tone's notes
 * notched out, then everything faded out but sound that lasts: louder than `FLOOR` for 80 ms or
 * more (gaps of 30 ms bridged), or still going at its end. */
export function withoutToneEcho(pcm: Int16Array): Int16Array<ArrayBuffer> {
  let samples: Float64Array = Float64Array.from(pcm);
  for (const hz of START_TONE_HZ) samples = notch(notch(samples, hz), hz);
  const gain = fade(lasting(samples));
  return Int16Array.from(samples, (v, i) =>
    Math.max(-32_768, Math.min(32_767, Math.round(v * (gain[i] ?? 0)))),
  );
}

function notch(x: Float64Array, hz: number): Float64Array {
  const w = (2 * Math.PI * hz) / RATE;
  const alpha = Math.sin(w) / (2 * NOTCH_Q);
  const b0 = 1 / (1 + alpha);
  const b1 = (-2 * Math.cos(w)) / (1 + alpha);
  const a2 = (1 - alpha) / (1 + alpha);
  const y = new Float64Array(x.length);
  let [x1, x2, y1, y2] = [0, 0, 0, 0];
  x.forEach((v, i) => {
    const out = b0 * v + b1 * x1 + b0 * x2 - b1 * y1 - a2 * y2;
    y[i] = out;
    [x2, x1, y2, y1] = [x1, v, y1, out];
  });
  return y;
}

/** Per sample, 1 inside sound that lasts, else 0. */
function lasting(samples: Float64Array): Float64Array {
  const frames = Math.ceil(samples.length / FRAME);
  const loud = Array.from({ length: frames }, (_, f) => {
    const frame = samples.subarray(f * FRAME, (f + 1) * FRAME);
    return Math.sqrt(frame.reduce((sum, v) => sum + v * v, 0) / frame.length) >= FLOOR;
  });
  const keep = new Float64Array(samples.length);
  for (let start = 0; start < frames;) {
    if (!loud[start]) {
      start += 1;
      continue;
    }
    let end = start;
    for (let f = start + 1; f < frames && f - end <= GAP_FRAMES; f++) if (loud[f]) end = f;
    if (end - start + 1 >= SHORTEST_FRAMES || end === frames - 1)
      keep.fill(1, start * FRAME, Math.min(samples.length, (end + 1) * FRAME));
    start = end + 1;
  }
  return keep;
}

/** `keep` with 5 ms ramps, so muting makes no click of its own. */
function fade(keep: Float64Array): Float64Array {
  const sums = new Float64Array(keep.length + 1);
  let total = 0;
  keep.forEach((v, i) => {
    total += v;
    sums[i + 1] = total;
  });
  return keep.map((_, i) => {
    const from = Math.max(0, i - FADE / 2);
    const to = Math.min(keep.length, i + FADE / 2);
    return ((sums[to] ?? 0) - (sums[from] ?? 0)) / (to - from);
  });
}
