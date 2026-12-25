// The routines routines.test.tsx and routines-unfinished.test.tsx read.
import { act, screen, within } from "@testing-library/react";
import { vi } from "vitest";
import type { Routine, RoutineSuggestion, RoutineTemplate } from "../../src/renderer/api/routines";
import { FakeEngine } from "./fake-engine";
import { FakeRoutines } from "./fake-routines";
import { openMainWindow, railTo, signIn } from "./open-main-window";

export const NOW = new Date(2026, 9, 9, 9, 30);

const template = (
  id: string,
  name: string,
  description: string,
  sentence: string,
  uses: string | null = "Calendar, Gmail",
  fits = true,
): RoutineTemplate => ({ id, name, description, sentence, uses, fits, suggestion: null });

export const MEETING_PREP =
  "Every weekday at 8 am, brief me on each of today's meetings with people outside my company.";
/** The templates as Atlas lists them (`routine.templates`), in its order: the first four are the
 * say box's chips. With Google connected, every one but those needing a CRM fits. */
export const TEMPLATES: readonly RoutineTemplate[] = [
  template(
    "replies-i-owe",
    "Replies I owe",
    "Weekdays at 8 am, who's waiting on your reply, each with a draft.",
    "Every weekday at 8 am, find who is waiting on my reply.",
    "Gmail",
  ),
  template(
    "meeting-prep",
    "Meeting prep",
    "Weekdays at 8 am, a brief on each meeting with people outside your company.",
    MEETING_PREP,
  ),
  template(
    "week-ahead",
    "Week ahead",
    "Sundays at 6 pm, your coming week day by day.",
    "Every Sunday at 6 pm, lay out my coming week day by day.",
  ),
  template(
    "pipeline-recap",
    "Pipeline recap",
    "Mondays at 8 am, what changed in your pipeline last week.",
    "Every Monday at 8 am, recap last week's pipeline.",
    "CRM",
    false,
  ),
  template(
    "deals-gone-quiet",
    "Deals gone quiet",
    "Fridays at 4 pm, big deals with no reply, a nudge drafted for each.",
    "Every Friday at 4 pm, find the deals that went quiet.",
    "CRM, Gmail",
    false,
  ),
  template(
    "customer-check-ins",
    "Customer check-ins",
    "On the 1st, customers you haven't talked to in 30 days.",
    "On the 1st of every month at 9 am, list the customers I haven't talked to.",
    "Gmail",
  ),
  template(
    "overnight-prospecting",
    "Overnight prospecting",
    "Weekdays at 3 am, new people who fit who you sell to.",
    "Every weekday at 3 am, find new prospects.",
    "Web search, Gmail",
  ),
  template(
    "account-news",
    "Account news",
    "Mondays at 7 am, what's new at your key accounts.",
    "Every Monday at 7 am, check my key accounts.",
    null,
  ),
  template(
    "manager-one-on-one-prep",
    "Manager 1:1 prep",
    "Weekdays at 7 am, a brief before each 1:1.",
    "Every weekday at 7 am, prepare my 1:1s.",
    "Calendar",
  ),
  template(
    "companies-to-contact",
    "Companies to contact this week",
    "Mondays at 8 am, companies showing buying signs.",
    "Every Monday at 8 am, list the companies to contact.",
    null,
  ),
];
export const at = (day: number, hour: number, minute = 0) =>
  new Date(2026, 9, day, hour, minute).toISOString();

export const routine = (over: Partial<Routine> & Pick<Routine, "id" | "name">): Routine => ({
  does: `${over.name}.`,
  cadence: "every morning",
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
  ...over,
});

export const MARKET = routine({
  id: "own-market",
  name: "Monday market read",
  does: "Reads the six market sources and writes the market page.",
  cadence: "every Monday at 7 am",
  next: at(12, 7),
  runs: [{ at: at(5, 7, 2), status: "ran", output: { said: "Wrote the market page" } }],
});
export const COLD = routine({
  id: "own-cold",
  name: "Deals gone cold",
  cadence: "every Friday at 4 pm",
  on: false,
});
export const BUILT_INS = [
  routine({
    id: "brief",
    name: "Morning brief",
    display: { icon: "cal" },
    builtIn: true,
    runs: [
      {
        at: at(9, 7, 2),
        status: "ran",
        output: { said: "Morning brief: 3 waiting for your yes" },
      },
    ],
  }),
  routine({
    id: "replies",
    name: "Inbox replies",
    display: { icon: "mail" },
    builtIn: true,
    cadence: "every 10 min, 6 am to 10 pm",
  }),
  routine({
    id: "follow",
    name: "Quiet-thread follow-up",
    display: { icon: "sales" },
    builtIn: true,
    on: false,
  }),
  routine({
    id: "tracker",
    name: "Commitment tracker",
    display: { icon: "check" },
    builtIn: true,
    cadence: "after meetings",
    hasRuns: false,
    runsLeftOut: false,
  }),
];
export const PIPELINE: RoutineSuggestion = {
  id: "s-pipeline",
  name: "Friday pipeline recap",
  what: "recap the week's pipeline changes",
  cadence: "every Friday at 5 pm",
  evidence: "You wrote a pipeline recap the last three Fridays.",
};

export async function openRoutines(
  routines = new FakeRoutines([MARKET, COLD, ...BUILT_INS], [], TEMPLATES),
  more = {},
  engine = new FakeEngine(),
) {
  const page = await openMainWindow({ engine, sources: { ...routines.sources, ...more } });
  await railTo(page.user, "Routines");
  await screen.findByRole("heading", { level: 1, name: "Routines" });
  return page;
}

/** Atlas stops answering, and once it has been out of reach 20 s the window says it is offline. */
export async function goOffline(engine: FakeEngine) {
  signIn.verdict = "unreachable";
  engine.refusing = true;
  await act(async () => engine.drop());
  await act(() => vi.advanceTimersByTimeAsync(21_000));
}

export const yours = () => screen.getByRole("region", { name: "Your routines" });
export const rowOf = (name: string): HTMLElement => {
  const row = within(yours()).getByRole("button", { name }).closest("li");
  if (!row) throw new Error(`no row for ${name}`);
  return row;
};
export const sayBox = () =>
  screen.getByRole("textbox", { name: "Tell Atlas what to do, and when" });
export const sayRoutine = () => screen.getByRole("button", { name: "Make the routine" });
export const openNewRoutine = async (user: {
  type: (element: Element, text: string) => Promise<void>;
}) => {
  await user.type(
    await screen.findByRole("textbox", { name: "Tell Atlas what to do, and when" }),
    "{Enter}",
  );
};
export const suggestionOf = (name: string): HTMLElement =>
  within(screen.getByRole("region", { name: "Suggested for you" })).getByRole("article", { name });
