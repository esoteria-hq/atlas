// An answer written out a word at a time, each word keeping its whitespace so markdown survives.
import { useEffect, useState } from "react";
import { ANSWER_WORD_MS, answerWords, revealMs } from "../../../shared/capsule-pace";
import { useReducedMotion } from "../../lib/reduced-motion";
import { every } from "../../lib/timers";

const IS_WORD = /[\p{L}\p{N}]/u;

export function revealedAt(text: string, elapsedMs: number): string {
  const totalMs = revealMs(text);
  if (elapsedMs >= totalMs) return text;
  const tokens = text.trim().match(/\S+\s*/g) ?? [];
  const total = answerWords(text);
  const perWordMs = total > 0 ? Math.min(ANSWER_WORD_MS, totalMs / total) : ANSWER_WORD_MS;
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

/** `text` as written out so far, whole under reduced motion or `instant`. Key by `text` unless
 * `instant`. */
export function useReveal(text: string, instant = false): string {
  const [elapsed, setElapsed] = useState(0);
  const whole = useReducedMotion() || instant;
  const total = revealMs(text);
  useEffect(() => {
    if (whole || total <= 0) return;
    const start = Date.now();
    const stop = every(ANSWER_WORD_MS, () => {
      const now = Date.now() - start;
      setElapsed(now);
      if (now >= total) stop();
    });
    return stop;
  }, [whole, total]);
  return whole || elapsed >= total ? text : revealedAt(text, elapsed);
}
