// How much of each of the user's plans is used, and what their own key spent today
// (`model_key.usage`). The engine asks each plan's own program, with no turn spent, and answers
// from a reading at most a minute old. Read again when a reply ends, as that is what uses a plan.
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type {
  AtPlanLimit,
  UsagePlan,
  PlanUsageView,
  PlanWindowView,
  SubscriptionName,
} from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";

const PLAN_USAGE = ["model_key.usage"] as const;

const FRESH_MS = 60_000;
const NEARLY_USED_UP = 80;

export const PLAN_NAME: Record<UsagePlan, string> = {
  claude: "Claude",
  chatgpt: "ChatGPT",
  gemini: "Gemini",
};

/** The plan an Atlas Code program works on, by the harness's id. */
export const PLAN_OF_PROGRAM: Readonly<Partial<Record<string, UsagePlan>>> = {
  claude_code: "claude",
  codex: "chatgpt",
  antigravity: "gemini",
};

/** The plan that runs `model`, as a chat's own choice names it; null for a key's or a server's. */
export function planOfModel(model: string | null): SubscriptionName | null {
  const name = model?.trim().toLowerCase() ?? "";
  if (/^(claude-|(claude|sonnet|opus|haiku)$)/.test(name)) return "claude";
  return /^(gpt-|o1|o3|o4|codex)[^/]*$/.test(name) ? "chatgpt" : null;
}

const planUsageQuery = (engine: EngineClient, programs: readonly UsagePlan[]) =>
  queryOptions({
    queryKey: [...PLAN_USAGE, ...programs],
    queryFn: () => {
      const ask = (names: readonly UsagePlan[]) =>
        engine.request("model_key.usage", { programs: [...names] });
      // An engine of an earlier release knows no Gemini plan, and refuses the whole ask for it.
      const known = programs.filter((name) => name !== "gemini");
      return known.length === programs.length
        ? ask(programs)
        : ask(programs).catch(() => ask(known));
    },
    staleTime: FRESH_MS,
  });

/** `programs` adds the plans coding programs are signed in to, connected to the chats or not. */
export function usePlanUsage(programs: readonly UsagePlan[] = [], enabled = true) {
  const engine = useEngine();
  const queries = useQueryClient();
  useEffect(
    () =>
      engine.on("message.complete", () => {
        // Every view that shows the figures hears this: the first ask answers them all.
        void queries.invalidateQueries({ queryKey: PLAN_USAGE }, { cancelRefetch: false });
      }),
    [engine, queries],
  );
  return useQuery({ ...planUsageQuery(engine, programs), enabled }).data;
}

/** `name`'s plan among `plans`: when the chats and a coding program sign in to it apart, the
 * program's, which is read last. */
export const planNamed = (
  plans: readonly PlanUsageView[] | undefined,
  name: UsagePlan | null | undefined,
): PlanUsageView | undefined => plans?.filter((plan) => plan.name === name).at(-1);

/** The plan whose turn it is in a chat whose user chose `picked`: that one, or at its limit the
 * other their chats run on, when Atlas may switch by itself (`atLimit`). */
export function planAnswering(
  plans: readonly PlanUsageView[],
  picked: UsagePlan | null,
  atLimit: AtPlanLimit = "switch",
): UsagePlan | null {
  const chats = plans.filter((plan) => plan.role !== "program");
  const own = chats.find((plan) => plan.name === picked) ?? chats[0];
  if (!own?.limited_until || atLimit !== "switch") return own?.name ?? null;
  return chats.find((plan) => plan.name !== own.name && !plan.limited_until)?.name ?? own.name;
}

/** The limit of `plan` nearest its end that holds whatever model the user picks. */
export function tightest(plan: PlanUsageView | undefined): PlanWindowView | null {
  const all = (plan?.windows ?? []).filter((each) => !each.model);
  return all.reduce<PlanWindowView | null>(
    (most, each) => (most === null || each.used_percent > most.used_percent ? each : most),
    null,
  );
}

export const isNearlyUsedUp = (window: PlanWindowView | null): boolean =>
  window !== null && window.used_percent >= NEARLY_USED_UP;

/** Whether nothing more runs on `plan` until a limit of it starts again. */
export const isUsedUp = (plan: PlanUsageView | undefined): boolean =>
  Boolean(plan?.limited_until) || (tightest(plan)?.used_percent ?? 0) >= 100;

/** "54% used", rounded so that only a limit wholly used up reads 100. */
export function usedWords(window: PlanWindowView): string {
  const shown = window.used_percent >= 100 ? 100 : Math.min(99, Math.round(window.used_percent));
  return `${shown}% used`;
}
