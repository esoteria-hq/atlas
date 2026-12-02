// An answer written out a word at a time (old Atlas shared/pill-sheet.ts's pacer, ADR-368): it
// arrives whole and the sheet pays it out, each word keeping the whitespace after it, so markdown's
// lines and lists survive in every prefix.
import { useEffect, useState } from "react";
import { ANSWER_WORD_MS, answerWords, revealMs } from "../../../shared/capsule-pace";
import { useReducedMotion } from "../../lib/reduced-motion";
import { every } from "../../lib/timers";

/** A word as capsule-pace counts it: marks with no letters or digits ride with the next word. */
const IS_WORD = /[\p{L}\p{N}]/u;

/** What of `text` is on the sheet `elapsedMs` after it arrived: the first word at once, then one
 * more every ANSWER_WORD_MS, or as many a beat as it takes to be whole by capsule-pace's
 * `revealMs` (600 ms at most, P25). */
export function revealedAt(text: string, elapsedMs: number): string {
  const tokens = text.trim().match(/\S+\s*/g) ?? [];
  const total = answerWords(text);
  const perWordMs = total > 0 ? Math.min(ANSWER_WORD_MS, revealMs(text) / total) : ANSWER_WORD_MS;
  let words = Math.floor(Math.max(0, elapsedMs) / perWordMs) + 1;
  let end = tokens.length;
  for (let i = 0; i < tokens.length; i++) {
    if (!IS_WORD.test(tokens[i] ?? "")) continue;
    words--;
    if (words === 0) {
      end = i + 1;
      break;
    }
  }
  return tokens.slice(0, end).join("").trimEnd();
}

/** `text` as written out so far; whole under reduced motion (turned on mid-answer, the rest lands
 * at once). Key the caller by `text`, so a new answer starts again from its first word. */
export function useReveal(text: string): string {
  const [elapsed, setElapsed] = useState(0);
  const whole = useReducedMotion();
  const total = revealMs(text);
  useEffect(() => {
    if (whole) return;
    const start = Date.now();
    const stop = every(ANSWER_WORD_MS, () => {
      const now = Date.now() - start;
      setElapsed(now);
      if (now >= total) stop();
    });
    return stop;
  }, [whole, total]);
  return whole ? text : revealedAt(text, elapsed);
}
