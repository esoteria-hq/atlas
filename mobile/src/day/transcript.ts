import type { TranscriptTurn } from "../../../desktop/src/contract/generated";

export function elapsed(seconds: number) {
  const n = Math.max(Math.floor(seconds), 0);
  const two = (v: number) => String(v).padStart(2, "0");
  return (
    (n >= 3600 ? Math.floor(n / 3600) + ":" : "") +
    two(Math.floor(n / 60) % 60) +
    ":" +
    two(n % 60)
  );
}
export function findTurns(turns: TranscriptTurn[], filter: string) {
  const term = filter.trim().toLowerCase();
  return term
    ? turns.filter((t) =>
        (t.speaker + " " + t.text).toLowerCase().includes(term),
      )
    : turns;
}
