// Home's greeting (old Atlas apps/desktop/src/renderer/lib/greeting.ts `greetingsFor`,
// `pickGreeting`; paper/format.ts `firstOf`): one line drawn from those true of this moment, its
// part of the day and its weekday, fresh each time Home opens; a user new to Atlas is welcomed to
// it instead. Three fixed lines by the hour said "Good morning" at 1am and the same words
// forever (live 2026-10-22).

/** The five parts of the day: night until 5, morning until noon, afternoon until 5, evening until
 * 10, late after. 11pm is a long evening; 2am is something else. */
export type DayPart = "night" | "morning" | "afternoon" | "evening" | "late";

export function dayPartAt(hour: number): DayPart {
  if (hour < 5) return "night";
  if (hour < 12) return "morning";
  if (hour < 17) return "afternoon";
  if (hour < 22) return "evening";
  return "late";
}

/** Every part but night: past midnight the date has turned, but 1am Tuesday is still the user's
 * Monday night, so no weekday line greets it. */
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
  /** The line for a user Atlas can't name yet; absent, the line always names them. */
  plain?: string;
  /** The line naming the user at `{name}`; absent, the line never names anyone. */
  named?: string;
  /** The parts of the day it is true in; absent, every one. */
  parts?: readonly DayPart[];
  /** The weekdays it is true on, 0 for Sunday; absent, every day. */
  days?: readonly number[];
}

// R103: only the hour or the weekday, said plainly. The rest that came in from the old app on
// 2026-10-22 were another assistant's greetings with our name in them; a livelier set is a copy
// round Akash rates, not a list we inherit.
const LINES: readonly Line[] = [
  // The hour. Past ten and through the night it is still the user's evening.
  { plain: "Good morning", named: "Good morning, {name}", parts: ["morning"] },
  { plain: "Good afternoon", named: "Good afternoon, {name}", parts: ["afternoon"] },
  { plain: "Good evening", named: "Good evening, {name}", parts: TONIGHT },

  // The day of the week.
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

/** The name Atlas greets the rep by: titles skipped, "Avery, Jordan" is Jordan, "Jordan Avery,
 * Jr." is Jordan, a word's trailing punctuation dropped (an initial keeps its dot), and a name
 * that is only a title stays whole. */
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

/** Every greeting true of `now` for the user, each ending once: what Home may say. A `firstVisit`
 * is welcomed as one, never as a return (a return greeting met a brand-new user, live
 * 2026-10-24). */
export function homeGreetings(now: Date, name: string | null, firstVisit = false): string[] {
  const first = name ? firstOf(name) : "";
  if (firstVisit) return [first ? `Welcome to Atlas, ${first}.` : "Welcome to Atlas."];
  const part = dayPartAt(now.getHours());
  const day = now.getDay();
  return LINES.flatMap((line) => {
    if (line.parts && !line.parts.includes(part)) return [];
    if (line.days && !line.days.includes(day)) return [];
    const said = first && line.named ? line.named.replace("{name}", first) : line.plain;
    return said ? [/[.!?]$/.test(said) ? said : `${said}.`] : [];
  });
}

/** The greeting `draw` (in [0, 1), fixed for one visit to Home) lands on among those true of
 * `now`: "Good morning, Dana.", "Good evening, Dana.", "Happy Friday, Dana." */
export function homeGreeting(
  now: Date,
  name: string | null,
  draw: number,
  firstVisit = false,
): string {
  const lines = homeGreetings(now, name, firstVisit);
  return lines[Math.min(lines.length - 1, Math.floor(draw * lines.length))] ?? "Hello.";
}
