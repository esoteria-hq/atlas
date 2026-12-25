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
const SHORTEST_FRAMES = 8;
/** A sound's loud part: its frames that, with the tone's notes and their 2nd and 3rd harmonics
 * notched out, are still within 30 dB of its loudest moment and keep their sound over the room,
 * and as heard are over the room (its quietest tenth, 6 dB up) and -70 dBFS. Judged against the
 * room notched, a soft vowel near the notes fell under it. Counted that way the clean or
 * distorted tone is 0 to 20 ms loud in any room under the floor, a 70 ms burst wherever it starts
 * at most 60 ms, and a word loses at most 12 dB (an "oh" whose overtones fall on both notes), so
 * an 80 ms first syllable at a normal level measures 80 ms. */
const LOUD_PART = 10 ** (-30 / 20);
const ROOM_PERCENTILE = 0.1;
const OVER_ROOM = 2;
const QUIETEST = 32_768 * 10 ** (-70 / 20);
/** A frame whose sound over the room loses more than 20 dB to the notches is the tone: a word
 * loses at most 12 dB. */
const MOSTLY_TONE = 10 ** (-20 / 20);
const GAP_FRAMES = 3;
/** A sound taken for the tone is faded to 30 ms past where it was within 20 dB of its loudest, as
 * heard (its echo in the room with it), and what follows is judged on its own: soft speech right
 * after a short loud sound is kept. */
const HEARD_LOUD = 10 ** (-20 / 20);
const PAST_LOUD_FRAMES = 3;
/** The quiet just before a kept sound is kept too: a soft speaker's /s/ or /f/. */
const LEAD_FRAMES = 10;
const FADE = RATE / 200;
/** At both ends the moment goes back to the mic's own audio over 20 ms, so it meets the audio
 * around it with no jump. */
const EDGE = RATE / 50;
/** With no echo cancelling the tone is notched out this long after it plays: the tone (0.23 s), up
 * to half a second late as `TONE_ECHO_MS` allows, and the room. */
const NOTCHED_FOR = (RATE * 8) / 10;
/** The tone's notes and their 2nd and 3rd harmonics, which a speaker that distorts it adds. */
const TONE_HZ = [...new Set(START_TONE_HZ.flatMap((hz) => [hz, hz * 2, hz * 3]))];
/** How wide each notch is: wide where it only measures, narrower where the engine hears the
 * result, which still takes out a pure note whole and leaves more of a vowel near it. */
const NOTCH_Q = 3;
const HEARD_NOTCH_Q = 6;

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

/** Test the two actual chime frequencies before cutting into a clean voice.
 * A 40 ms Goertzel window covers even a short echo. Overlap by half a window. */
const CHIME_WINDOW = 4 * FRAME;
const CHIME_BINS = START_TONE_HZ.map((hz) => 2 * Math.cos((2 * Math.PI * hz) / RATE));
const CHIME_SHARE = 0.1;

function hasChime(samples: Float64Array): boolean {
  const limit = Math.min(samples.length, NOTCHED_FOR);
  if (limit < CHIME_WINDOW) return true;
  for (let offset = 0; offset + CHIME_WINDOW <= limit; offset += CHIME_WINDOW / 2) {
    let power = 0;
    for (let i = offset; i < offset + CHIME_WINDOW; i++) power += (samples[i] ?? 0) ** 2;
    if (power < CHIME_WINDOW * QUIETEST ** 2) continue;
    let notes = 0;
    for (const coefficient of CHIME_BINS) {
      let previous = 0;
      let older = 0;
      for (let i = offset; i < offset + CHIME_WINDOW; i++) {
        const current = (samples[i] ?? 0) + coefficient * previous - older;
        older = previous;
        previous = current;
      }
      notes += previous ** 2 + older ** 2 - coefficient * previous * older;
    }
    if (2 * notes >= CHIME_SHARE * CHIME_WINDOW * power) return true;
  }
  return false;
}

/** `pcm`, the mic's first `TONE_ECHO_MS` after the tone (16 kHz PCM16), with what in its first
 * 0.4 s is quieter than `FLOOR`, or a sound starting there whose loud part lasts under 80 ms (gaps
 * of 30 ms bridged), faded out, unless that sound is still going at the end of a press that goes
 * on. Everything after is kept as the mic gave it. */
export function withoutToneEcho(
  pcm: Int16Array,
  { echoCancelling = true, endsTake = false, heard }: ToneEchoOptions = {},
): Int16Array<ArrayBuffer> {
  const n = pcm.length;
  const raw = new Float64Array(n);
  for (let i = 0; i < n; i++) raw[i] = pcm[i] ?? 0;
  const notched = withoutNotes(raw, TONE_HZ);
  const filter = !echoCancelling && hasChime(raw);
  const source = filter ? notchedEarly(raw, withoutNotes(raw, START_TONE_HZ, HEARD_NOTCH_Q)) : raw;
  const { keep, early } = kept(levels(source), levels(notched), n, endsTake, filter);
  heard?.(early);
  const gain = fade(keep);
  const last = endsTake ? Infinity : n - 1;
  const out = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    const v = raw[i] ?? 0;
    const edge = Math.max(0, 1 - i / EDGE, 1 - (last - i) / EDGE);
    const cleaned = (source[i] ?? 0) * (gain[i] ?? 0);
    out[i] = Math.max(-32_768, Math.min(32_767, Math.round(edge * v + (1 - edge) * cleaned)));
  }
  return out;
}

/** Each 10 ms frame's RMS. */
function levels(samples: Float64Array): number[] {
  const n = samples.length;
  const count = Math.ceil(n / FRAME);
  const out: number[] = [];
  for (let f = 0; f < count; f++) {
    const start = f * FRAME;
    const end = Math.min(n, start + FRAME);
    let sum = 0;
    for (let i = start; i < end; i++) {
      const v = samples[i] ?? 0;
      sum += v * v;
    }
    out.push(Math.sqrt(sum / (end - start)));
  }
  return out;
}

/** Per sample of `length`, 1 where it is kept, else 0; and the early sounds as judged: by `level`
 * for where a sound is, by `toneless` (the tone's notes notched out) for how long it is loud. */
function kept(
  level: number[],
  toneless: number[],
  length: number,
  endsTake: boolean,
  filter: boolean,
): { keep: Float64Array; early: EarlySound[] } {
  const frames = level.length;
  const loud = level.map((rms) => rms >= FLOOR);
  const quietest = (of: number[]) =>
    [...of].sort((a, b) => a - b)[Math.floor(frames * ROOM_PERCENTILE)] ?? 0;
  const room = quietest(level);
  const tonelessRoom = quietest(toneless);
  const loudest = Math.max(room * OVER_ROOM, QUIETEST);
  const keep = new Float64Array(length);
  const at = (frame: number) => Math.min(length, frame * FRAME);
  keep.fill(1, at(EARLY_FRAMES));
  const early: EarlySound[] = [];
  // A chime heard without echo cancellation can arrive after the usual
  // 400 ms. Check the later attack only when the notes were present.
  const until = filter ? NOTCHED_FOR / FRAME : EARLY_FRAMES;
  for (let start = 0; start < Math.min(frames, until);) {
    if (!loud[start]) {
      start += 1;
      continue;
    }
    let end = start;
    for (let f = start + 1; f < frames && f - end <= GAP_FRAMES; f++) if (loud[f]) end = f;
    const peak = Math.max(...level.slice(start, end + 1));
    const strong = (of: number[], within: number) =>
      of.slice(start, end + 1).flatMap((rms, f) => (rms >= within ? [start + f] : []));
    const loudPart = strong(toneless, peak * LOUD_PART).filter(
      (f) =>
        (level[f] ?? 0) >= loudest &&
        (toneless[f] ?? 0) ** 2 - tonelessRoom ** 2 >=
          ((level[f] ?? 0) ** 2 - room ** 2) * MOSTLY_TONE ** 2,
    );
    const loudFrames = loudPart.length;
    // Preserve late speech even for a short syllable. Only suppress a
    // late transient when no sustained non-tone sound accompanies it.
    const minimum = start >= EARLY_FRAMES ? 3 : SHORTEST_FRAMES;
    const lasting = loudFrames >= minimum || (!endsTake && end === frames - 1);
    let next = end + 1;
    if (lasting) {
      let lead = start;
      while (lead > 0 && start - lead < LEAD_FRAMES && !loud[lead - 1]) lead -= 1;
      keep.fill(1, at(lead), at(end + 1));
    } else {
      const heardLoud = Math.max(
        strong(level, peak * HEARD_LOUD).at(-1) ?? start,
        loudPart.at(-1) ?? start,
      );
      next = Math.min(end + 1, heardLoud + 1 + PAST_LOUD_FRAMES);
      keep.fill(0, at(start), at(next));
    }
    if (start < EARLY_FRAMES)
      early.push({
        fromMs: start * 10,
        ms: (next - start) * 10,
        loudMs: loudFrames * 10,
        dbfs: Math.round(20 * Math.log10(peak / 32_768)),
        kept: lasting,
      });
    start = next;
  }
  return { keep, early };
}

/** `keep` with 5 ms ramps, so muting makes no click of its own. */
function fade(keep: Float64Array): Float64Array {
  const n = keep.length;
  const sums = new Float64Array(n + 1);
  let total = 0;
  for (let i = 0; i < n; i++) {
    total += keep[i] ?? 0;
    sums[i + 1] = total;
  }
  const half = FADE / 2;
  const out = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    const from = i > half ? i - half : 0;
    const to = i + half < n ? i + half : n;
    out[i] = ((sums[to] ?? 0) - (sums[from] ?? 0)) / (to - from);
  }
  return out;
}

/** `samples` with `notes` notched out, twice each. */
function withoutNotes(samples: Float64Array, notes: readonly number[], q = NOTCH_Q): Float64Array {
  if (notes.length === 0) return samples;
  const n = samples.length;
  const mid = new Float64Array(n);
  const out = new Float64Array(n);
  let src: Float64Array = samples;
  for (const hz of notes) {
    notchInto(src, mid, hz, q);
    notchInto(mid, out, hz, q);
    src = out;
  }
  return src;
}

/** `samples` as `notched` for `NOTCHED_FOR`, then going back to them over 20 ms. */
function notchedEarly(samples: Float64Array, notched: Float64Array): Float64Array {
  const n = samples.length;
  const out = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    const back = Math.min(1, Math.max(0, (i - NOTCHED_FOR) / EDGE));
    out[i] = back * (samples[i] ?? 0) + (1 - back) * (notched[i] ?? 0);
  }
  return out;
}

function notchInto(x: Float64Array, y: Float64Array, hz: number, q: number): void {
  const w = (2 * Math.PI * hz) / RATE;
  const alpha = Math.sin(w) / (2 * q);
  const b0 = 1 / (1 + alpha);
  const b1 = (-2 * Math.cos(w)) / (1 + alpha);
  const a2 = (1 - alpha) / (1 + alpha);
  let x1 = 0;
  let x2 = 0;
  let y1 = 0;
  let y2 = 0;
  for (let i = 0; i < x.length; i++) {
    const v = x[i] ?? 0;
    const out = b0 * v + b1 * x1 + b0 * x2 - b1 * y1 - a2 * y2;
    y[i] = out;
    x2 = x1;
    x1 = v;
    y2 = y1;
    y1 = out;
  }
}
