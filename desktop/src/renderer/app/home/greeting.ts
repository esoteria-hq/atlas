// Home's greeting: one calm timestamped line true of this moment on the user's clock.
import { clockIn, dateIn } from "../../lib/time";

/** The weekday and 12-hour clock `now` falls on, on the clock of `zone`, else this computer's. */
export const momentIn = (now: Date, zone: string | null | undefined) => ({
  weekday: dateIn(now, zone, { weekday: "long" }),
  clock: clockIn(now, zone).replace("midnight", "12 am"),
});

const TITLE = /^(dr|mr|mrs|ms|mx|miss|prof|sir|dame|rev|fr)\.?$/i;
const SUFFIX = /^(jr|sr|ii|iii|iv|phd|md|esq|cpa|mba)\.?$/i;

export function firstOf(name: string): string {
  const all = name.replace(/\s+/g, " ").trim();
  const [before, after] = all.split(/\s*,\s*/, 2);
  const afterWords = (after ?? "").split(" ").filter(Boolean);
  const reversed =
    after && afterWords.length > 0 && !SUFFIX.test(`${afterWords[0]?.replace(/[,.;:]+$/, "")}.`);
  const words = (reversed ? after : before || all)
    .split(" ")
    .map((word) => (/^\p{L}\.$/u.test(word) ? word : word.replace(/[,.;:]+$/, "")))
    .filter(Boolean);
  return words.find((word) => !TITLE.test(word)) ?? all;
}

export function homeGreetings(
  now: Date,
  name: string | null,
  firstVisit = false,
  zone?: string | null,
): string[] {
  const first = name ? firstOf(name) : "";
  if (firstVisit) {
    if (!first) return ["Welcome to Atlas."];
    return [/[.!?]$/.test(first) ? `Welcome to Atlas, ${first}` : `Welcome to Atlas, ${first}.`];
  }
  const { weekday, clock } = momentIn(now, zone);
  return [first ? `${weekday} ${clock} · Ready, ${first}` : `${weekday} ${clock} · Ready`];
}

/** The greeting `draw` (in [0, 1), fixed for one visit) lands on among those true of `now`. */
export function homeGreeting(
  now: Date,
  name: string | null,
  draw: number,
  firstVisit = false,
  zone?: string | null,
): string {
  const lines = homeGreetings(now, name, firstVisit, zone);
  return lines[Math.min(lines.length - 1, Math.floor(draw * lines.length))] ?? "Ready";
}
