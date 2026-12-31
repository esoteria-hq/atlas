// Settings › Spending, Settings › Rules' Stop everything and the banner while stopped, over `/ws`.
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import type { SafetyState } from "../../contract/generated";
import { AlreadyDone, type EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";

const SAFETY_KEY = ["safety"] as const;

const safetyQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: SAFETY_KEY,
    queryFn: () => engine.request("safety.read", {}),
    staleTime: 10_000,
  });

export function useSafety() {
  return useQuery(safetyQuery(useEngine()));
}

function asSafetyState(state: SafetyState): SafetyState {
  return {
    active: state.active,
    reason: state.reason,
    engaged_at: state.engaged_at,
    engaged_by: state.engaged_by,
    released_at: state.released_at,
    hourly_spent_usd: state.hourly_spent_usd,
    hourly_cap_usd: state.hourly_cap_usd,
    daily_spent_usd: state.daily_spent_usd,
    daily_cap_usd: state.daily_cap_usd,
  };
}

/** Mutations for emergency stop/resume and rolling USD spend caps; keeps `SAFETY_KEY` in sync. */
export function useSafetyActions() {
  const engine = useEngine();
  const queries = useQueryClient();

  const apply = async (next: SafetyState | AlreadyDone): Promise<SafetyState | null> => {
    if (next instanceof AlreadyDone) {
      await queries.invalidateQueries({ queryKey: SAFETY_KEY, exact: true });
      return null;
    }
    const clean = asSafetyState(next);
    queries.setQueryData<SafetyState>(SAFETY_KEY, clean);
    return clean;
  };

  return {
    stop: async (reason: string) =>
      apply(await engine.once("safety.emergency_stop", { reason: reason.trim() })),
    resume: async () => apply(await engine.once("safety.emergency_resume", {})),
    saveSpendCaps: async (hourlyCapUsd: number | null, dailyCapUsd: number | null) =>
      apply(
        await engine.once("safety.set_spend_caps", {
          hourly_cap_usd: hourlyCapUsd,
          daily_cap_usd: dailyCapUsd,
        }),
      ),
  };
}
