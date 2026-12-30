// Sample routines for development (see sample.ts); changes last until the window reloads.
import type {
  Routine,
  RoutineToSave,
  RoutineReading,
  RoutineSuggestion,
  RoutineTemplate,
} from "../../src/renderer/api/routines";
import { scheduleSaid } from "../../src/renderer/api/routines";
import { lower } from "../../src/renderer/lib/words";
import { sleep } from "../../src/renderer/lib/timers";
import { hourIn, weekdayIn } from "../../src/renderer/lib/time";
import { onTheirClock, SAMPLE_ZONE } from "./sample-dates";

const WEEK = [0, 1, 2, 3, 4, 5, 6];

/** The days a schedule's fifth field names: "*", "1-5" or "1,4". */
const daysOf = (field: string) =>
  WEEK.filter(
    (day) =>
      field === "*" ||
      field.split(",").some((part) => {
        const [from = 0, to = from] = part.split("-").map(Number);
        return day >= from && day <= to;
      }),
  );

/** When a daily or weekly schedule strikes on each of `days` from today, on the user's clock. */
function strikesOn(cron: string, days: readonly number[]): string[] {
  const [minute = "0", hour = "0", , , week = "*"] = cron.split(" ");
  return days
    .map((day) => onTheirClock(day, Number(hour), Number(minute)))
    .filter((at) => daysOf(week).includes(weekdayIn(new Date(at), SAMPLE_ZONE)));
}

const nextOf = (cron: string): string | null =>
  strikesOn(cron, [...WEEK, 7]).find((at) => Date.parse(at) > Date.now()) ?? null;

/** Its runs this week, newest first, each two minutes after its hour; `said` in turn. */
const ranAt = (cron: string, said: readonly string[]): Routine["runs"] =>
  strikesOn(cron, [0, -1, -2, -3, -4, -5, -6, -7])
    .map((at) => new Date(Date.parse(at) + 2 * 60_000))
    .filter((at) => at.getTime() < Date.now())
    .map((at, i) => ({
      at: at.toISOString(),
      status: "ran" as const,
      output: { said: said[i % said.length] ?? "" },
    }));

/** When a routine of the user's runs: its words, its next run and what Atlas saves it by. */
const keeps = (cron: string) => ({
  cadence: lower(scheduleSaid(cron)),
  next: nextOf(cron),
  schedule: {
    trigger: { kind: "schedule" as const, cron, timezone: null },
    timezone: SAMPLE_ZONE,
    endsAt: null,
  },
});

const routine = (r: Partial<Routine> & Pick<Routine, "id" | "name" | "does" | "cadence">) => ({
  builtIn: false,
  on: true,
  muted: false,
  stopReason: null,
  stopNote: null,
  runCount: 0,
  failureCount: 0,
  checkScript: null,
  next: null,
  running: false,
  hasRuns: true,
  runsLeftOut: false,
  runs: [],
  ...(r.builtIn ? {} : { editing: { instruction: r.does, revision: 1 } }),
  ...r,
});

/** The next ten minutes of the user's day, 6 am to 10 pm, that the inbox is read on. */
function nextMail(): string {
  const at = Date.now() + 10 * 60_000;
  const hour = hourIn(at, SAMPLE_ZONE);
  if (hour >= 6 && hour < 22) return new Date(at).toISOString();
  return onTheirClock(hour < 6 ? 0 : 1, 6);
}

const MARKET = "0 7 * * 1";
const PIPELINE = "0 7 * * 1-5";
const TEAM = "0 16 * * 5";
const BRIEF = "0 6 * * *";

let routines: Routine[] = [
  routine({
    id: "own-market",
    name: "Monday market read",
    does: "Reads the six market sources and writes the market page.",
    ...keeps(MARKET),
    runs: ranAt(MARKET, ["Wrote the market page"]),
  }),
  routine({
    id: "own-pipeline",
    name: "Pipeline check",
    does: "Checks the pipeline for deals with no next step, and writes it up.",
    ...keeps(PIPELINE),
    runs: ranAt(PIPELINE, ["Four deals with no next step", "Two deals with no next step"]),
  }),
  routine({
    id: "own-team",
    name: "Team numbers",
    does: "Sends your team the week's numbers.",
    ...keeps(TEAM),
    runs: ranAt(TEAM, ["Sent the team the week's numbers"]),
  }),
  routine({
    id: "own-cold",
    name: "Deals gone cold",
    does: "The deals with no reply in two weeks, each with a nudge drafted.",
    ...keeps(TEAM),
    next: null,
    on: false,
    worth: [{ usd: 31_500, book: "grow", basis: "nudges on three cold deals, last month" }],
  }),
  routine({
    id: "brief:morning",
    name: "Morning brief",
    display: { icon: "sun" },
    builtIn: true,
    does: "Reads the night, then tells you what actually needs you.",
    cadence: "every day at 6 am",
    next: nextOf(BRIEF),
    runs: ranAt(BRIEF, ["3 waiting for your yes", "Nothing waits for you"]),
  }),
  routine({
    id: "replies",
    name: "Inbox replies",
    display: { icon: "mail" },
    builtIn: true,
    does: "Sorts the new mail and drafts every reply worth sending.",
    cadence: "every 10 min, 6 am to 10 pm",
    worth: [{ usd: 6_400, book: "save", basis: "two late-fee disputes answered on time" }],
    next: nextMail(),
    runs: [12, 22, 32].map((ago) => ({
      at: new Date(Date.now() - ago * 60_000).toISOString(),
      status: "ran" as const,
      output: {
        said: ago === 32 ? "Read 6 new emails; 2 needed a draft" : "No new mail; nothing to draft",
      },
    })),
  }),
  routine({
    id: "follow-up",
    name: "Quiet-thread follow-up",
    display: { icon: "sales" },
    builtIn: true,
    does: "Notices when someone who replied goes quiet, and drafts the follow-up.",
    cadence: "with the inbox",
    runs: [
      {
        at: new Date(Date.now() - 12 * 60_000).toISOString(),
        status: "ran",
        output: { said: "Drafted 1 follow-up" },
      },
    ],
    worth: [
      { usd: 18_000, book: "grow", basis: "follow-ups on four quiet threads" },
      { usd: 4_200, book: "save", basis: "a renewal thread picked back up" },
    ],
  }),
  routine({
    id: "commitments",
    name: "Commitment tracker",
    display: { icon: "check" },
    builtIn: true,
    does: "Keeps what was promised in a meeting, by you and to you, on the write-up and your brief.",
    cadence: "after meetings",
    hasRuns: false,
    runsLeftOut: false,
  }),
];

let suggestions: RoutineSuggestion[] = [
  {
    id: "s-pipeline",
    area: "sales",
    name: "Friday pipeline recap",
    what: "recap the week's pipeline changes: new deals, moved stages and anything slipping",
    cadence: "every Friday at 5 pm",
    evidence: "You wrote a pipeline recap by hand the last three Fridays.",
    draft: {
      instruction: "Recap the week's pipeline changes: new deals, moved stages, anything slipping.",
      schedule: "0 17 * * 5",
      next: nextOf("0 17 * * 5"),
    },
  },
];

export const sampleRoutines = async () => ({
  routines,
  worth: routines.flatMap((r) => r.worth ?? []),
});

export async function sampleSetRoutineOn(id: string, on: boolean) {
  routines = routines.map((r) => (r.id === id ? { ...r, on } : r));
}

const deleted = new Map<string, Routine>();

export async function sampleDeleteRoutine(id: string) {
  const gone = routines.find((r) => r.id === id);
  if (gone) deleted.set(id, gone);
  routines = routines.filter((r) => r.id !== id);
}

export async function sampleRestoreRoutine(id: string) {
  const back = deleted.get(id);
  if (back) routines = [back, ...routines];
}

export const sampleRunRoutine = async () => "started" as const;

/** "Friday", "weekday" or "day" as a schedule's fifth field. */
const weekField = (day: string): string => {
  if (/^weekday$/i.test(day)) return "1-5";
  const at = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"].indexOf(
    day.slice(0, 3).toLowerCase(),
  );
  return at < 0 ? "*" : String(at);
};

/** A sentence read the simple way: "every Friday at 4, …" runs on Fridays at 4 pm. */
export async function sampleReadRoutine(sentence: string): Promise<RoutineReading> {
  await sleep(600);
  const when = /^every (\w+day) at (\d{1,2})\s*(am|pm)?/i.exec(sentence);
  const hour = when ? Number(when[2]) : 0;
  const pm = when ? (when[3] ? when[3].toLowerCase() === "pm" : hour < 8 || hour === 12) : false;
  const h24 = pm && hour !== 12 ? hour + 12 : !pm && hour === 12 ? 0 : hour;
  const task = sentence.replace(/^[^,]*,\s*/, "");
  return {
    name: task
      .split(" ")
      .slice(1, 5)
      .join(" ")
      .replace(/^./, (c) => c.toUpperCase()),
    description: `${task.replace(/^./, (c) => c.toUpperCase())}.`,
    trigger: when ? { kind: "schedule", cron: `0 ${h24} * * ${weekField(when[1] ?? "")}` } : null,
    scheduleSaid: when ? `Every ${when[1]} at ${hour} ${pm ? "pm" : "am"}` : null,
    task,
    problem: when ? null : "Say when it runs, like “every Friday at 4”.",
  };
}

export async function sampleSaveRoutine(draft: RoutineToSave) {
  await sleep(250);
  const { trigger } = draft;
  const kept = trigger.kind === "schedule" ? keeps(trigger.cron) : { schedule: { trigger } };
  const was = routines.find((r) => r.id === draft.editing?.id);
  const saved = routine({
    ...was,
    id: was?.id ?? `own-${Date.now()}`,
    name: draft.name,
    does: draft.description,
    cadence: draft.cadence,
    ...kept,
    editing: { instruction: draft.task, revision: (was?.editing?.revision ?? 0) + 1 },
  });
  routines = was ? routines.map((r) => (r.id === was.id ? saved : r)) : [saved, ...routines];
  return null;
}

/** The morning brief at another time ("07:30"). */
export async function sampleSetBriefTime(time: string) {
  const [hour = 0, minute = 0] = time.split(":").map(Number);
  const cron = `${minute} ${hour} * * *`;
  routines = routines.map((r) =>
    r.id === "brief:morning" ? { ...r, cadence: lower(scheduleSaid(cron)), next: nextOf(cron) } : r,
  );
}

export const sampleRoutineSuggestions = async () => suggestions;

export async function sampleAddSuggestion(id: string) {
  const offer = suggestions.find((s) => s.id === id);
  suggestions = suggestions.filter((s) => s.id !== id);
  if (offer) {
    routines = [
      routine({
        id: `own-${id}`,
        name: offer.name,
        does: offer.what,
        cadence: offer.cadence,
        ...(offer.draft?.schedule ? keeps(offer.draft.schedule) : {}),
      }),
      ...routines,
    ];
  }
}

const dismissed = new Map<string, RoutineSuggestion>();

export async function sampleDismissSuggestion(id: string) {
  const offer = suggestions.find((s) => s.id === id);
  if (offer) dismissed.set(id, offer);
  suggestions = suggestions.filter((s) => s.id !== id);
}

export async function sampleRestoreSuggestion(id: string) {
  const back = dismissed.get(id);
  if (back) suggestions = [...suggestions, back];
}

const template = (
  id: string,
  name: string,
  description: string,
  sentence: string,
): RoutineTemplate => ({
  id,
  name,
  description,
  sentence,
  fits: true,
  uses: "Calendar, Gmail",
  suggestion: null,
});

export const sampleRoutineTemplates = async () => [
  template(
    "meeting-prep",
    "Meeting prep",
    "Weekdays at 8 am, a brief on each meeting with people outside your company.",
    "Every weekday at 8 am, brief me on each of today's meetings with people outside my company.",
  ),
  template(
    "week-ahead",
    "Week ahead",
    "Sundays at 6 pm, your coming week day by day.",
    "Every Sunday at 6 pm, lay out my coming week day by day.",
  ),
  template(
    "customer-check-ins",
    "Customer check-ins",
    "Mondays at 9 am, customers you haven't talked to in 30 days.",
    "Every Monday at 9 am, list the customers I haven't talked to in 30 days.",
  ),
  template(
    "account-news",
    "Account news",
    "Mondays at 7 am, what's new at your key accounts.",
    "Every Monday at 7 am, tell me what's new at my key accounts.",
  ),
];
