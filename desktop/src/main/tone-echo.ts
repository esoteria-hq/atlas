// The start tone as the mic hears it back through the speakers, taken out before the speech engine
// hears it. Left in, the engine heard it as a word ("Full.", "Sure.") in about half of the
// verifier's presses: a tapped press that heard nothing stayed open, and a double tap pasted it.
import { START_TONE_HZ } from "../shared/start-tone";

/** How long after the tone plays the mic may still give it back: the tone (0.2 s), up to half a
 * second late, and a margin. */
export const TONE_ECHO_MS = 1_200;

const RATE = 16_000;
const FRAME = RATE / 100;
/** Measured in the container: the echo cancelling lets a burst of the tone through, 40-70 ms long
 * from 90-120 ms after it plays, then a residue about -62 dBFS for a quarter second. Below this
 * floor is that residue, not a voice: a soft one is about -42 dBFS. */
const FLOOR = 32_768 * 10 ** (-51 / 20);
/** A sound starting this soon after the tone whose loud part is shorter than `SHORTEST_FRAMES` is
 * the tone: a user answering it hasn't begun speaking yet. Later, every sound is kept as it is. */
const EARLY_FRAMES = 40;
const SHORTEST_FRAMES = 12;
/** A sound's loud part: where, with the tone's notes notched out, it is still within 20 dB of its
 * loudest moment. Notched, the tone and its echo in the room fall far below that; a word loses at
 * most 12 dB (an "oh" whose overtones fall on both notes). */
const LOUD_PART = 10 ** (-20 / 20);
const GAP_FRAMES = 3;
/** The quiet just before a kept sound is kept too: a soft speaker's /s/ or /f/. */
const LEAD_FRAMES = 10;
const FADE = RATE / 200;
/** At both ends the moment goes back to the mic's own audio over 20 ms, so it meets the audio
 * around it with no jump. */
const EDGE = RATE / 50;
/** With no echo cancelling the tone's notes are notched out this long after it plays: the tone
 * (0.23 s), the speakers' delay and the room. */
const NOTCHED_FOR = (RATE * 6) / 10;
const NOTCH_Q = 3;

/** A sound starting in the moment's first 0.4 s, for the log: where, how long in all and in its
 * loud part, how loud at most, and whether it was kept. */
export interface EarlySound {
  fromMs: number;
  ms: number;
  loudMs: number;
  dbfs: number;
  kept: boolean;
}

export interface ToneEchoOptions {
  /** Whether the browser turned echo cancelling on for this press's mic. Without it the whole tone
   * comes back, and its notes are notched out first, at some cost to vowels near them. */
  echoCancelling?: boolean;
  /** The press ended inside the moment: no audio follows it, so its end needs no way back, and a
   * sound reaching that end is judged like any other. */
  endsTake?: boolean;
  /** Told the moment's early sounds. */
  heard?: (sounds: EarlySound[]) => void;
}

/** `pcm`, the mic's first `TONE_ECHO_MS` after the tone (16 kHz PCM16), with what in its first
 * 0.4 s is quieter than `FLOOR`, or a sound starting there whose loud part lasts under 120 ms (gaps
 * of 30 ms bridged), faded out, unless that sound is still going at the end of a press that goes
 * on. Everything after is kept as the mic gave it. */
export function withoutToneEcho(
  pcm: Int16Array,
  { echoCancelling = true, endsTake = false, heard }: ToneEchoOptions = {},
): Int16Array<ArrayBuffer> {
  const raw = Float64Array.from(pcm);
  const notched = withoutNotes(raw);
  const source = echoCancelling ? raw : notchedEarly(raw, notched);
  const { keep, early } = kept(levels(source), levels(notched), raw.length, endsTake);
  heard?.(early);
  const gain = fade(keep);
  const last = endsTake ? Infinity : raw.length - 1;
  return Int16Array.from(raw, (v, i) => {
    const edge = Math.max(0, 1 - i / EDGE, 1 - (last - i) / EDGE);
    const cleaned = (source[i] ?? 0) * (gain[i] ?? 0);
    return Math.max(-32_768, Math.min(32_767, Math.round(edge * v + (1 - edge) * cleaned)));
  });
}

/** Each 10 ms frame's RMS. */
function levels(samples: Float64Array): number[] {
  return Array.from({ length: Math.ceil(samples.length / FRAME) }, (_, f) => {
    const frame = samples.subarray(f * FRAME, (f + 1) * FRAME);
    return Math.sqrt(frame.reduce((sum, v) => sum + v * v, 0) / frame.length);
  });
}

/** Per sample of `length`, 1 where it is kept, else 0; and the early sounds as judged: by `level`
 * for where a sound is, by `toneless` (the tone's notes notched out) for how long it is loud. */
function kept(
  level: number[],
  toneless: number[],
  length: number,
  endsTake: boolean,
): { keep: Float64Array; early: EarlySound[] } {
  const frames = level.length;
  const loud = level.map((rms) => rms >= FLOOR);
  const keep = new Float64Array(length);
  const at = (frame: number) => Math.min(length, frame * FRAME);
  keep.fill(1, at(EARLY_FRAMES));
  const early: EarlySound[] = [];
  for (let start = 0; start < Math.min(frames, EARLY_FRAMES);) {
    if (!loud[start]) {
      start += 1;
      continue;
    }
    let end = start;
    for (let f = start + 1; f < frames && f - end <= GAP_FRAMES; f++) if (loud[f]) end = f;
    const peak = Math.max(...level.slice(start, end + 1));
    const strong = toneless
      .slice(start, end + 1)
      .flatMap((rms, f) => (rms >= peak * LOUD_PART ? [f] : []));
    const loudFrames = strong.length ? (strong.at(-1) ?? 0) - (strong[0] ?? 0) + 1 : 0;
    const lasting = loudFrames >= SHORTEST_FRAMES || (!endsTake && end === frames - 1);
    if (lasting) {
      let lead = start;
      while (lead > 0 && start - lead < LEAD_FRAMES && !loud[lead - 1]) lead -= 1;
      keep.fill(1, at(lead), at(end + 1));
    } else keep.fill(0, at(start), at(end + 1));
    early.push({
      fromMs: start * 10,
      ms: (end - start + 1) * 10,
      loudMs: loudFrames * 10,
      dbfs: Math.round(20 * Math.log10(peak / 32_768)),
      kept: lasting,
    });
    start = end + 1;
  }
  return { keep, early };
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

/** `samples` with the tone's notes notched out, twice each. */
function withoutNotes(samples: Float64Array): Float64Array {
  let notched = samples;
  for (const hz of START_TONE_HZ) notched = notch(notch(notched, hz), hz);
  return notched;
}

/** `samples` as `notched` for `NOTCHED_FOR`, then going back to them over 20 ms. */
function notchedEarly(samples: Float64Array, notched: Float64Array): Float64Array {
  return samples.map((v, i) => {
    const back = Math.min(1, Math.max(0, (i - NOTCHED_FOR) / EDGE));
    return back * v + (1 - back) * (notched[i] ?? 0);
  });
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
