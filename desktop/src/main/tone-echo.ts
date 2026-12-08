// The start tone as the mic hears it back through the speakers, taken out before the speech engine
// hears it. Left in, the engine heard it as a word ("Full.", "Sure.") in about half of the
// verifier's presses: a tapped press that heard nothing stayed open, and a double tap pasted it.

/** How long after the tone plays the mic may still give it back: the tone (0.2 s), up to half a
 * second late, and a margin. */
export const TONE_ECHO_MS = 1_200;

const RATE = 16_000;
const FRAME = RATE / 100;
/** Measured in the container: the echo cancelling lets a burst of the tone through, 40-70 ms long
 * from 90-120 ms after it plays, then a residue about -62 dBFS for a quarter second. Below this
 * floor is that residue, not a voice: a soft one is about -42 dBFS. */
const FLOOR = 32_768 * 10 ** (-51 / 20);
/** A sound starting this soon after the tone and shorter than `SHORTEST_FRAMES` is the burst: a
 * user answering the tone hasn't begun speaking yet. Later, a sound of any length is kept. */
const BURST_BY_FRAMES = 40;
const SHORTEST_FRAMES = 8;
const GAP_FRAMES = 3;
const FADE = RATE / 200;
/** At both ends the moment goes back to the mic's own audio over 20 ms, so it meets the audio
 * around it with no jump. */
const EDGE = RATE / 50;

/** `pcm`, the mic's first `TONE_ECHO_MS` after the tone (16 kHz PCM16), faded out where it is
 * quieter than `FLOOR`, and where a sound starting in its first 0.4 s lasts under 80 ms (gaps of
 * 30 ms bridged) and isn't still going at its end. Nothing else changes. `endsTake` when the
 * press ended inside the moment: no audio follows it, so its end needs no way back. */
export function withoutToneEcho(pcm: Int16Array, endsTake = false): Int16Array<ArrayBuffer> {
  const gain = fade(lasting(pcm));
  const last = endsTake ? Infinity : pcm.length - 1;
  return Int16Array.from(pcm, (v, i) => {
    const edge = Math.max(0, 1 - i / EDGE, 1 - (last - i) / EDGE);
    return Math.round(v * Math.max(gain[i] ?? 0, edge));
  });
}

/** Per sample, 1 inside sound that lasts, else 0. */
function lasting(pcm: Int16Array): Float64Array {
  const frames = Math.ceil(pcm.length / FRAME);
  const loud = Array.from({ length: frames }, (_, f) => {
    const frame = pcm.subarray(f * FRAME, (f + 1) * FRAME);
    return Math.sqrt(frame.reduce((sum, v) => sum + v * v, 0) / frame.length) >= FLOOR;
  });
  const keep = new Float64Array(pcm.length);
  for (let start = 0; start < frames;) {
    if (!loud[start]) {
      start += 1;
      continue;
    }
    let end = start;
    for (let f = start + 1; f < frames && f - end <= GAP_FRAMES; f++) if (loud[f]) end = f;
    if (start >= BURST_BY_FRAMES || end - start + 1 >= SHORTEST_FRAMES || end === frames - 1)
      keep.fill(1, start * FRAME, Math.min(pcm.length, (end + 1) * FRAME));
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
