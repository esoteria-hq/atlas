// The time card's data (FIX-SPEC-PILL P48): times offered on a question, best first, a showing-lane
// card the chat draws too. The engine's field (the scheduling skill's time options on a question,
// asked of Vivek on ESO-106) is not in the contract yet; until it is, this is the one seam, read
// from the question with `timeOptionsOf`, held to its bounds, and drawn only when present.

export interface TimeOption {
  /** The words the choice is answered with (the question's own option, when it has one). */
  label: string;
  /** When it starts and ends (ISO), drawn in the user's own zone. */
  start: string;
  end: string;
  /** Everyone is free (a filled dot); someone has a conflict (a hollow one). */
  free: boolean;
  /** One line of why, which says the conflict in words: the dot is never the only channel. */
  reason: string;
  /** The other side's time, in words, when their zone differs ("9am in London"). */
  theirs?: string;
}

const OPTIONS_MOST = 4;

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const words = (value: unknown, most = 60): string | null =>
  typeof value === "string" && value.trim() ? value.slice(0, most) : null;
const when = (value: unknown): string | null =>
  typeof value === "string" && !Number.isNaN(Date.parse(value)) ? value : null;

/** The question's time options, best first, at most four; null when it carries none or any is
 * malformed (then the question shows as words and chips, as today). */
export function timeOptionsOf(question: unknown): TimeOption[] | null {
  const raw = isRecord(question) ? Reflect.get(question, "time_options") : undefined;
  if (!Array.isArray(raw) || raw.length === 0) return null;
  const kept: TimeOption[] = [];
  for (const option of raw.slice(0, OPTIONS_MOST)) {
    if (!isRecord(option)) return null;
    const label = words(option["label"]);
    const start = when(option["start"]);
    const end = when(option["end"]);
    const reason = words(option["reason"], 80);
    if (!label || !start || !end || !reason || typeof option["free"] !== "boolean") return null;
    const theirs = words(option["theirs"], 40);
    kept.push({ label, start, end, free: option["free"], reason, ...(theirs && { theirs }) });
  }
  return kept;
}
