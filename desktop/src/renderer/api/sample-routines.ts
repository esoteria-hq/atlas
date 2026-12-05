// Sample routines for development (see sample.ts): two of the rep's own (the Monday market read,
// and a Friday look at deals gone cold, switched off), Atlas's built-in routines with this week's
// runs, and one suggestion. Changes last until the window reloads; dated from the moment they're
// read.
import type { Routine, RoutineToSave, RoutineReading, RoutineSuggestion } from "./routines";
import { on, sinceLast, untilNext } from "./sample-dates";
import { sleep } from "../lib/timers";

const routine = (r: Partial<Routine> & Pick<Routine, "id" | "name" | "does" | "cadence">) => ({
  builtIn: false,
  on: true,
  next: null,
  running: false,
  hasRuns: true,
  runs: [],
  ...r,
});

let routines: Routine[] = [
  routine({
    id: "own-market",
    name: "Monday market read",
    does: "Reads the six market sources and writes the market page.",
    cadence: "every Monday at 7 am",
    next: on(untilNext(1), 7),
    runs: [{ at: on(sinceLast(1), 7, 2), status: "ran", said: "Wrote the market page" }],
  }),
  // The two the rest of the sample names: the pipeline check's report and the team's Friday
  // numbers (What Atlas did shows both).
  routine({
    id: "own-pipeline",
    name: "Pipeline check",
    does: "Checks the pipeline for deals with no next step, and writes it up.",
    cadence: "every weekday at 7 am",
    next: on(1, 7),
    runs: [{ at: on(0, 7), status: "ran", said: "Four deals with no next step" }],
  }),
  routine({
    id: "own-team",
    name: "Team numbers",
    does: "Sends your team the week's numbers.",
    cadence: "every Friday at 4 pm",
    next: on(untilNext(5), 16),
    runs: [{ at: on(sinceLast(5), 17), status: "ran", said: "Sent the team the week's numbers" }],
  }),
  routine({
    id: "own-cold",
    name: "Deals gone cold",
    does: "The deals with no reply in two weeks, each with a nudge drafted.",
    cadence: "every Friday at 4 pm",
    on: false,
    worth: [{ usd: 31_500, book: "grow", basis: "nudges on three cold deals, last month" }],
  }),
  routine({
    id: "brief",
    name: "Morning brief",
    icon: "cal",
    builtIn: true,
    does: "Reads the night, then tells you what actually needs you.",
    cadence: "every morning",
    next: on(1, 7),
    runs: [{ at: on(0, 7, 2), status: "ran", said: "Morning brief: 3 waiting for your yes" }],
  }),
  routine({
    id: "replies",
    name: "Inbox replies",
    icon: "mail",
    builtIn: true,
    does: "Sorts the new mail and drafts every reply worth sending.",
    cadence: "every 10 min, 6 am to 10 pm",
    worth: [{ usd: 6_400, book: "save", basis: "two late-fee disputes answered on time" }],
    // Every ten minutes inside its window: ten minutes from now by day, 6 am tomorrow by night.
    next:
      new Date().getHours() >= 6 && new Date().getHours() < 22
        ? new Date(Date.now() + 10 * 60_000).toISOString()
        : on(1, 6),
    runs: [
      { at: on(0, 9, 21), status: "ran", said: "No new mail; nothing to draft" },
      { at: on(0, 9, 11), status: "ran", said: "No new mail; nothing to draft" },
      { at: on(0, 9, 1), status: "ran", said: "Read 6 new emails; 2 needed a draft" },
    ],
  }),
  routine({
    id: "follow-up",
    name: "Quiet-thread follow-up",
    icon: "sales",
    builtIn: true,
    does: "Notices when someone who replied goes quiet, and drafts the follow-up.",
    cadence: "with the inbox",
    runs: [{ at: on(0, 9, 21), status: "ran", said: "Drafted 1 follow-up" }],
    worth: [
      { usd: 18_000, book: "grow", basis: "follow-ups on four quiet threads" },
      { usd: 4_200, book: "save", basis: "a renewal thread picked back up" },
    ],
  }),
  routine({
    id: "commitments",
    name: "Commitment tracker",
    icon: "check",
    builtIn: true,
    does: "Keeps what was promised in a meeting, by you and to you, on the write-up and your brief.",
    cadence: "after meetings",
    hasRuns: false,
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
  },
];

// The sample world's routines each reach deals of their own, so their figures add up to the total.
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

/** A sentence read the simple way: "every Friday at 4, …" runs on Fridays at 4 pm. */
export async function sampleReadRoutine(sentence: string): Promise<RoutineReading> {
  await sleep(600);
  const when = /^every (\w+day) at (\d{1,2})\s*(am|pm)?/i.exec(sentence);
  // "at 7 am" stays morning; a bare hour reads as working hours (8 to 11 am, else pm).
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
    trigger: when ? { kind: "schedule", cron: `0 ${h24} * * ${when[1]}` } : null,
    scheduleSaid: when ? `Every ${when[1]} at ${hour} ${pm ? "pm" : "am"}` : null,
    task,
    problem: when ? null : "Say when it runs, like “every Friday at 4”.",
  };
}

export async function sampleSaveRoutine(draft: RoutineToSave) {
  const saved = routine({
    id: draft.id ?? `own-${Date.now()}`,
    name: draft.name,
    does: draft.description,
    cadence: draft.cadence,
  });
  routines = draft.id
    ? routines.map((r) => (r.id === draft.id ? { ...r, ...saved, runs: r.runs } : r))
    : [saved, ...routines];
  return null;
}

export const sampleRoutineSuggestions = async () => suggestions;

export async function sampleAddSuggestion(id: string) {
  const offer = suggestions.find((s) => s.id === id);
  suggestions = suggestions.filter((s) => s.id !== id);
  if (offer) {
    routines = [
      routine({ id: `own-${id}`, name: offer.name, does: offer.what, cadence: offer.cadence }),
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
