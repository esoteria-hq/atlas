// What a chat says where another AI took over in it.
import type { HistoryAiChange } from "../../contract/generated";
import { nextWhenOf } from "./time";
import { cap } from "./words";

/** "2:29 am", "tomorrow 7 am", "Mon 7 am": today needs no naming where a limit is the subject. */
export const resetWords = (at: number, now: number): string =>
  nextWhenOf(at * 1000, new Date(now)).replace(/^today /, "");

export function aiChangeWords(change: Omit<HistoryAiChange, "kind">, now: number): string {
  const { ai, before, at_its_limit, until } = change;
  if (!at_its_limit) return `${cap(ai)} takes it from here`;
  return until !== null && until * 1000 > now
    ? `${cap(before)} is at its limit until ${resetWords(until, now)}. ${cap(ai)} takes it from here`
    : `${cap(before)} was at its limit. ${cap(ai)} took it from here`;
}
