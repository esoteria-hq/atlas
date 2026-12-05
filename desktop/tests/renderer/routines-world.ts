// The routines routines.test.tsx and routines-unfinished.test.tsx read.
import { act, screen, within } from "@testing-library/react";
import { vi } from "vitest";
import type { Routine, RoutineSuggestion } from "../../src/renderer/api/routines";
import { TEMPLATES } from "../../src/renderer/app/routines/routine-templates";
import { FakeEngine } from "./fake-engine";
import { FakeRoutines } from "./fake-routines";
import { openMainWindow, railTo, signIn } from "./open-main-window";

export const NOW = new Date(2026, 9, 9, 9, 30);
export const MEETING_PREP = TEMPLATES.find((t) => t.name === "Meeting prep")?.sentence;
export const at = (day: number, hour: number, minute = 0) =>
  new Date(2026, 9, day, hour, minute).toISOString();

export const routine = (over: Partial<Routine> & Pick<Routine, "id" | "name">): Routine => ({
  does: `${over.name}.`,
  cadence: "every morning",
  builtIn: false,
  on: true,
  next: null,
  running: false,
  hasRuns: true,
  runs: [],
  ...over,
});

export const MARKET = routine({
  id: "own-market",
  name: "Monday market read",
  does: "Reads the six market sources and writes the market page.",
  cadence: "every Monday at 7 am",
  next: at(12, 7),
  runs: [{ at: at(5, 7, 2), status: "ran", said: "Wrote the market page" }],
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
    icon: "cal",
    builtIn: true,
    runs: [{ at: at(9, 7, 2), status: "ran", said: "Morning brief: 3 waiting for your yes" }],
  }),
  routine({
    id: "replies",
    name: "Inbox replies",
    icon: "mail",
    builtIn: true,
    cadence: "every 10 min, 6 am to 10 pm",
  }),
  routine({
    id: "follow",
    name: "Quiet-thread follow-up",
    icon: "sales",
    builtIn: true,
    on: false,
  }),
  routine({
    id: "tracker",
    name: "Commitment tracker",
    icon: "check",
    builtIn: true,
    cadence: "after meetings",
    hasRuns: false,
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
  routines = new FakeRoutines([MARKET, COLD, ...BUILT_INS]),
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
  const card = within(yours()).queryByRole("article", { name });
  if (card) return card;
  const row = within(yours()).getByRole("button", { name }).closest("li");
  if (!row) throw new Error(`no row for ${name}`);
  return row;
};
export const sayRoutine = () => screen.getByRole("button", { name: /^Say a routine/ });
