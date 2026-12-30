// A recording's shape: who spoke when, from the times its transcript's lines carry.
import type { MeetingTranscriptTurn } from "../../api/meeting";

interface Stretch {
  /** The transcript line it starts on. */
  turn: number;
  /** Percent along the recording. */
  left: number;
  width: number;
}

interface Voice {
  name: string;
  stretches: Stretch[];
  /** Its share of the time anyone spoke, in percent. */
  share: number;
}

const VOICES_MOST = 5;
/** A line whose next one is far off is a pause, not a speech that long. */
const LONGEST_SEC = 90;

/** Each voice's stretches along `seconds`, whoever spoke most first; null when the lines carry too
 * few times to draw one. */
export function shapeOf(turns: readonly MeetingTranscriptTurn[], seconds: number): Voice[] | null {
  const timed = turns.flatMap(({ atSec, speaker }, turn) =>
    atSec === null || !speaker ? [] : [{ atSec, speaker, turn }],
  );
  const last = timed.at(-1);
  if (timed.length < 2 || !last || new Set(timed.map((line) => line.speaker)).size === 0)
    return null;
  const whole = Math.max(seconds, last.atSec + 1);
  const spoke = new Map<string, { stretches: Stretch[]; sec: number }>();
  for (const [i, line] of timed.entries()) {
    const until = Math.min(timed[i + 1]?.atSec ?? whole, line.atSec + LONGEST_SEC);
    const sec = Math.max(0, until - line.atSec);
    const voice = spoke.get(line.speaker) ?? { stretches: [], sec: 0 };
    voice.stretches.push({
      turn: line.turn,
      left: (line.atSec / whole) * 100,
      width: (sec / whole) * 100,
    });
    voice.sec += sec;
    spoke.set(line.speaker, voice);
  }
  const total = [...spoke.values()].reduce((sum, voice) => sum + voice.sec, 0) || 1;
  return [...spoke]
    .map(([name, { stretches, sec }]) => ({
      name,
      stretches,
      share: Math.round((sec / total) * 100),
    }))
    .sort((a, b) => b.share - a.share)
    .slice(0, VOICES_MOST);
}
