// Voice-activity and speech-content checks for a press in flight (`listening.ts`).
import { FILLER } from "../contract/generated";

// Measured on a Mac: a muted input reads 0 for nine chunks in ten, a quiet room about 0.04.
export const SILENT_RMS = 0.0005;
/** A take this much silence is the mic giving none: the start tone or a blip doesn't count. */
const SILENT_SHARE = 0.9;

/** A voice arriving: at least `VOICE_MS` of the last 300 ms 12 dB over the press's quiet (the
 * loudness 10% of its time since the tone is under, so one silent chunk can't make any room a
 * voice) and over -50 dBFS (noise suppression makes a quiet room digital silence), unless it is
 * the room (`isRoom`). A voice just begun, its last chunk loud, is looked at again in
 * `VOICE_MS`. */
export const LATELY_MS = 300;
export const VOICE_MS = 100;
const VOICE_OVER_QUIET = 4;
const QUIET_PERCENTILE = 0.1;
const VOICE_LEVEL = 10 ** (-50 / 20);
const VOICE_UNBROKEN_MS = 3_000;
const ROOM_HEARD_MS = 1_000;
const QUIET_AFTER_VOICE_MS = 1_000;
const SPOKEN_MS = 200;

export function silentTake(mic: { live: boolean; chunks: number; silentChunks: number }): boolean {
  return mic.live && mic.chunks > 0 && mic.silentChunks >= mic.chunks * SILENT_SHARE;
}

/** The loudness of one PCM16 chunk, 0 to 1. */
export function chunkLoudness(pcm: ArrayBuffer): number {
  const samples = new Int16Array(pcm);
  if (samples.length === 0) return 0;
  let sum = 0;
  for (const sample of samples) sum += sample * sample;
  return Math.sqrt(sum / samples.length) / 32768;
}

const FILLER_WORD = new RegExp(`^(?:${FILLER})$`, "i");

/** Whether `text` has a word in it, not only filler: only words keep a tapped press open, and a
 * take of filler alone types nothing (Deepgram leaves filler out; the local model hears a loud
 * click as "Uh"). Words with filler among them are typed as heard. */
export function spoken(text: string): boolean {
  return text.split(/[^\p{L}\p{N}']+/u).some((word) => word && !FILLER_WORD.test(word));
}

/** A voice seen arriving isn't over at its first pause: an engine on this computer has to have
 * heard past it with no words, and on the clock (Deepgram) the mic has to be quiet for a second.
 * A sentence begun about 4 s after the tone with a pause in its first second lost its words when
 * the press ended at that pause, a quarter second before the engine's look that heard them. */
export function voiceNotOver(press: {
  mic: {
    sinceTone: readonly { loudness: number; ms: number }[];
    toneAtMs: number;
    audioMs: number;
  };
  engineHeardMs?: number;
}): boolean {
  const voiceTo = lastVoice(press.mic.sinceTone, heardSinceTone(press));
  if (voiceTo === undefined) return false;
  if (press.engineHeardMs !== undefined) return press.engineHeardMs < press.mic.toneAtMs + voiceTo;
  return press.mic.audioMs - press.mic.toneAtMs - voiceTo < QUIET_AFTER_VOICE_MS;
}

/** How far past the tone an engine on this computer has heard, when it says. */
export function heardSinceTone(press: {
  engineHeardMs?: number;
  mic: { toneAtMs: number };
}): number | undefined {
  return press.engineHeardMs === undefined ? undefined : press.engineHeardMs - press.mic.toneAtMs;
}

/** Whether the loud stretch around chunk `at` is the room, not a voice: loud for over
 * `VOICE_UNBROKEN_MS` without a dip, with under `ROOM_HEARD_MS` of the room heard before it (the
 * mic gave digital silence until it), and, from an engine on this computer, heard a second past
 * its start with no words. A sentence after a pause can go 3.5 s without a dip: with the room
 * heard before it, or before the engine has heard it, it is a voice. */
function isRoom(
  chunks: readonly { loudness: number; ms: number }[],
  at: number,
  voiceLevel: number,
  heard: number | undefined,
): boolean {
  const loud = (k: number) => (chunks[k]?.loudness ?? 0) >= voiceLevel;
  let first = at;
  while (first > 0 && loud(first - 1)) first -= 1;
  let last = at;
  while (last < chunks.length - 1 && loud(last + 1)) last += 1;
  let unbroken = 0;
  for (let k = first; k <= last; k++) unbroken += chunks[k]?.ms ?? 0;
  if (unbroken <= VOICE_UNBROKEN_MS) return false;
  let startMs = 0;
  let roomMs = 0;
  for (let k = 0; k < first; k++) {
    const chunk = chunks[k];
    startMs += chunk?.ms ?? 0;
    if (chunk && chunk.loudness >= SILENT_RMS && chunk.loudness < voiceLevel) roomMs += chunk.ms;
  }
  if (roomMs >= ROOM_HEARD_MS) return false;
  return heard === undefined || heard >= startMs + ROOM_HEARD_MS;
}

/** Where, in ms since the tone, the last voice in `chunks` ended: a loud chunk with `SPOKEN_MS` of
 * the `LATELY_MS` up to it loud, not in the room. A click is too short to hold a press. */
function lastVoice(
  chunks: readonly { loudness: number; ms: number }[],
  heardMs: number | undefined,
): number | undefined {
  const voiceLevel = voiceLevelOf(chunks);
  const ends: number[] = [];
  let at = 0;
  for (const chunk of chunks) ends.push((at += chunk.ms));
  for (let n = chunks.length - 1; n >= 0; n--) {
    if ((chunks[n]?.loudness ?? 0) < voiceLevel) continue;
    let voiced = 0;
    let heard = 0;
    for (let k = n; k >= 0 && heard < LATELY_MS; k--) {
      const ms = Math.min(chunks[k]?.ms ?? 0, LATELY_MS - heard);
      heard += ms;
      if ((chunks[k]?.loudness ?? 0) >= voiceLevel) voiced += ms;
    }
    if (voiced >= SPOKEN_MS && !isRoom(chunks, n, voiceLevel, heardMs)) return ends[n];
  }
  return undefined;
}

/** How loud a chunk is to count as voice: 12 dB over the press's quiet, and -50 dBFS. */
function voiceLevelOf(chunks: readonly { loudness: number; ms: number }[]): number {
  const sorted = [...chunks].sort((a, b) => a.loudness - b.loudness);
  const total = chunks.reduce((sum, chunk) => sum + chunk.ms, 0);
  let below = 0;
  const quiet =
    sorted.find((chunk) => (below += chunk.ms) > total * QUIET_PERCENTILE)?.loudness ?? 0;
  return Math.max(VOICE_LEVEL, quiet * VOICE_OVER_QUIET);
}

/** Whether `chunks` end in a voice arriving (`VOICE_MS` of the last `LATELY_MS` loud enough), one
 * just begun (only the last chunk loud), or none. */
export function voiceLately(
  chunks: readonly { loudness: number; ms: number }[],
  heardMs: number | undefined,
): "arriving" | "begun" | "none" {
  const voiceLevel = voiceLevelOf(chunks);
  let heard = 0;
  let voiced = 0;
  for (let n = chunks.length - 1; n >= 0 && heard < LATELY_MS; n--) {
    const chunk = chunks[n];
    if (!chunk) break;
    const ms = Math.min(chunk.ms, LATELY_MS - heard);
    heard += ms;
    if (chunk.loudness >= voiceLevel) voiced += ms;
  }
  const last = chunks.length - 1;
  if ((chunks[last]?.loudness ?? 0) >= voiceLevel && isRoom(chunks, last, voiceLevel, heardMs))
    return "none";
  if (voiced >= VOICE_MS) return "arriving";
  return (chunks.at(-1)?.loudness ?? 0) >= voiceLevel ? "begun" : "none";
}
