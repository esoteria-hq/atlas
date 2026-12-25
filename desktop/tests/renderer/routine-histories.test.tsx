// A routine's panel beside the light list, against the whole list it stands in for: runs begin,
// finish, change their words and are skipped, the routine is pointed at, opened and closed, and
// answers land late, out of order or refused. Each case repeats from its seed.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it } from "vitest";
import type {
  RoutineListParams,
  RoutineView,
  SkippedOccurrence,
  TaskView,
} from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { engineRoutines, routinesApi } from "../../src/renderer/api/engine-routines";
import { readPagesAgainOnChange } from "../../src/renderer/api/page-changes";
import {
  useRoutineRuns,
  useRoutineRunsAhead,
  useRoutines,
  type Run,
} from "../../src/renderer/api/routines";
import { EngineClient, EngineError } from "../../src/shared/engine-client";
import { listedRuns } from "./fake-first-reads";

afterEach(cleanup);

const SEEDS = 30;
const MOST_MOVES = 40;

/** Marsaglia's xorshift32: the same numbers from the same seed. */
function numbers(seed: number) {
  let state = (seed + 1) * 2_654_435_761;
  return (below: number): number => {
    state ^= state << 13;
    state ^= state >>> 17;
    state ^= state << 5;
    return (state >>> 0) % below;
  };
}

const START = 1_760_000_000;
const UNFINISHED: readonly TaskView["status"][] = ["ready", "running", "waiting"];
const FINISHED: readonly TaskView["status"][] = ["completed", "failed", "stopped"];

function runOf(id: number, status: TaskView["status"], begun: number): TaskView {
  return {
    steps: [],
    id: `run-${id}`,
    session_id: `session-${id}`,
    instruction: "Check the partner portal.",
    parent_id: null,
    status,
    wait_reason: null,
    result: `Report ${id}.`,
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    created_at: begun,
    updated_at: begun,
  };
}

const watching = (runs: TaskView[], skipped: SkippedOccurrence[]): RoutineView => ({
  id: "watch",
  name: "Partner portal watch",
  instruction: "Check the partner portal.",
  description: "",
  trigger: { kind: "schedule", cron: "0 9 * * 1-5" },
  timezone: "UTC",
  enabled: true,
  next_at: null,
  runs,
  skipped,
});

type Asked = { answer: () => void; refuse?: () => void };

function aWindow(seed: number) {
  const pick = numbers(seed);
  let begun = START;
  let count = 0;
  const begin = (status: TaskView["status"]) => {
    count += 1;
    begun += 60 + pick(3_600);
    return runOf(count, status, begun);
  };
  let runs = Array.from({ length: pick(6) }, () => begin("completed")).reverse();
  let skipped: SkippedOccurrence[] = [];

  const asked: Asked[] = [];
  const now = (params: RoutineListParams) => ({
    routines: [listedRuns(watching(runs, skipped), params)],
    worth: [],
  });
  const engine = new EngineClient({ address: async () => null });
  const changes: (() => void)[] = [];
  Reflect.set(engine, "onProfileEvent", (event: string, heard: () => void) => {
    if (event === "routines.changed") changes.push(heard);
    return () => undefined;
  });
  Reflect.set(
    engine,
    "requestNewer",
    (_method: string, params: RoutineListParams) =>
      new Promise((resolve, reject) => {
        const answered = structuredClone(now(params));
        asked.push({
          answer: () => resolve(answered),
          ...(params.routine_id && {
            refuse: () => reject(new EngineError(-32_000, "Engine busy")),
          }),
        });
      }),
  );
  routinesApi.replace(engine, engineRoutines(engine));
  const whole = async (): Promise<Run[]> => {
    const all = { ...engine, requestNewer: () => Promise.resolve(now({ run_results: false })) };
    const listed = await engineRoutines(all as unknown as EngineClient).routines();
    return listed.routines[0]?.runs ?? [];
  };

  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  readPagesAgainOnChange(engine, queries);
  const wrapper = ({ children }: { children: ReactNode }) => (
    <EngineContext value={engine}>
      <QueryClientProvider client={queries}>{children}</QueryClientProvider>
    </EngineContext>
  );
  const page = renderHook(
    ({ open }: { open: boolean }) => {
      const routine = useRoutines().data?.routines[0];
      return {
        routine,
        ahead: useRoutineRunsAhead(),
        panel: useRoutineRuns(open ? routine : undefined),
      };
    },
    { wrapper, initialProps: { open: false } },
  );

  // Two answers never land in the same millisecond, as no two round trips do.
  const landed = () => act(() => new Promise((done) => setTimeout(done, 2)));
  const changed = () => changes.forEach((heard) => heard());
  const replace = (at: number, run: TaskView) => {
    runs = runs.map((one, place) => (place === at ? run : one));
  };
  const moves: (() => void)[] = [
    () => {
      runs = [begin(UNFINISHED[pick(3)] ?? "running"), ...runs].slice(0, 50);
      changed();
    },
    () => {
      const at = runs.findIndex((run) => UNFINISHED.includes(run.status));
      const run = runs[at];
      if (run) replace(at, { ...run, status: FINISHED[pick(3)] ?? "completed" });
      changed();
    },
    () => {
      const at = pick(runs.length || 1);
      const run = runs[at];
      if (run) replace(at, { ...run, result: `Report ${run.id}, again ${pick(1_000)}.` });
      changed();
    },
    () => {
      begun += 30;
      skipped = [{ at: begun, reason: "It was already running." }, ...skipped];
      changed();
    },
    () => page.rerender({ open: true }),
    () => page.rerender({ open: false }),
    () => {
      const { routine, ahead } = page.result.current;
      if (routine) ahead(routine);
    },
    () => asked.splice(pick(asked.length || 1), 1)[0]?.answer(),
    () => asked.splice(pick(asked.length || 1), 1)[0]?.answer(),
    () => asked.splice(pick(asked.length || 1), 1)[0]?.answer(),
    () => {
      const at = asked.findIndex((one) => one.refuse);
      if (at >= 0) asked.splice(at, 1)[0]?.refuse?.();
    },
  ];
  return {
    page,
    whole,
    move: async () => {
      act(() => moves[pick(moves.length)]?.());
      await landed();
    },
    settle: async () => {
      act(() => page.rerender({ open: true }));
      for (let quiet = 0, waits = 0; quiet < 3 && waits < 200; waits += 1) {
        await landed();
        quiet = asked.length ? 0 : quiet + 1;
        for (const one of asked.splice(0)) one.answer();
        await landed();
        const { panel } = page.result.current;
        if (panel.failed && !asked.length) act(() => panel.retry());
      }
    },
  };
}

it("shows what the whole list would once every answer lands, whatever came before", async () => {
  for (let seed = 0; seed < SEEDS; seed += 1) {
    const { page, whole, move, settle } = aWindow(seed);
    for (let moved = 0; moved < 3 + (seed % MOST_MOVES); moved += 1) {
      await move();
      const { routine, panel } = page.result.current;
      const shown = panel.runs.flatMap((run) => run.refs?.taskId ?? []);
      expect(new Set(shown).size, `seed ${seed}, move ${moved}: a run twice`).toBe(shown.length);
      const times = panel.runs.map((run) => run.at);
      expect(times, `seed ${seed}, move ${moved}: out of order`).toEqual(
        [...times].sort().reverse(),
      );
      const listed = (routine?.runs ?? []).flatMap((run) => run.refs?.taskId ?? []);
      if (shown.length)
        expect(shown, `seed ${seed}, move ${moved}: a listed run gone`).toEqual(
          expect.arrayContaining(listed),
        );
    }
    await settle();
    const { panel } = page.result.current;
    expect(panel, `seed ${seed}`).toMatchObject({ reading: false, failed: false });
    expect(panel.runs, `seed ${seed}`).toEqual(await whole());
    page.unmount();
  }
}, 60_000);
