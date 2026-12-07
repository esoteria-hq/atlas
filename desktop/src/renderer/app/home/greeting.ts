// Home's greeting: one line true of this moment, its part of the day and its weekday, on the
// user's clock.
import { hourIn, weekdayIn } from "../../lib/time";

export type DayPart = "night" | "morning" | "afternoon" | "evening" | "late";

export function dayPartAt(hour: number): DayPart {
  if (hour < 5) return "night";
  if (hour < 12) return "morning";
  if (hour < 17) return "afternoon";
  if (hour < 22) return "evening";
  return "late";
}

/** The part of the day and the weekday `now` falls on, on the clock of `zone`, else this
 * computer's. */
export const momentIn = (now: Date, zone: string | null | undefined) => ({
  part: dayPartAt(hourIn(now, zone)),
  day: weekdayIn(now, zone),
});

const DAYLIGHT: readonly DayPart[] = ["morning", "afternoon", "evening", "late"];
const TONIGHT: readonly DayPart[] = ["evening", "late", "night"];

const SUN = 0;
const MON = 1;
const TUE = 2;
const WED = 3;
const THU = 4;
const FRI = 5;
const SAT = 6;

interface Line {
  plain?: string;
  named?: string;
  parts?: readonly DayPart[];
  days?: readonly number[];
}

const LINES: readonly Line[] = [
  { plain: "Good morning", named: "Good morning, {name}", parts: ["morning"] },
  { plain: "Good afternoon", named: "Good afternoon, {name}", parts: ["afternoon"] },
  { plain: "Good evening", named: "Good evening, {name}", parts: TONIGHT },

  { plain: "Happy Monday", named: "Happy Monday, {name}", days: [MON], parts: DAYLIGHT },
  { plain: "Happy Tuesday", named: "Happy Tuesday, {name}", days: [TUE], parts: DAYLIGHT },
  { plain: "Happy Wednesday", named: "Happy Wednesday, {name}", days: [WED], parts: DAYLIGHT },
  { plain: "Happy Thursday", named: "Happy Thursday, {name}", days: [THU], parts: DAYLIGHT },
  { plain: "Happy Friday", named: "Happy Friday, {name}", days: [FRI], parts: DAYLIGHT },
  { plain: "Happy Saturday", named: "Happy Saturday, {name}", days: [SAT], parts: DAYLIGHT },
  { plain: "Happy Sunday", named: "Happy Sunday, {name}", days: [SUN], parts: DAYLIGHT },
];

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
  if (firstVisit) return [first ? `Welcome to Atlas, ${first}.` : "Welcome to Atlas."];
  const { part, day } = momentIn(now, zone);
  return LINES.flatMap((line) => {
    if (line.parts && !line.parts.includes(part)) return [];
    if (line.days && !line.days.includes(day)) return [];
    const said = first && line.named ? line.named.replace("{name}", first) : line.plain;
    return said ? [/[.!?]$/.test(said) ? said : `${said}.`] : [];
  });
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
  return lines[Math.min(lines.length - 1, Math.floor(draw * lines.length))] ?? "Hello.";
}
