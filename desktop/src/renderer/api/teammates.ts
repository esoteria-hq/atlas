// Persistent Teammates: roster, profiles, private memories, routines, attention, and live changes.
import { useEffect, useRef } from "react";
import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  OutcomeBudgetPeriod,
  OutcomeEndMode,
  OutcomeMetricAnswer,
  OutcomePlanDecision,
  RoutineView,
  TeammateAttentionItem,
  TeammateCodeSessionCard,
  TeammateCreateParams,
  TeammateMemoryKind,
  TeammateMemoryView,
  TeammateOutcomeGetResult,
  TeammateSkillView,
  TeammateTemplateDetailView,
  TeammateTemplatesResult,
  TeammateUpdateParams,
  TeammateView,
} from "../../contract/generated";
import { answerOf, type EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { followed } from "./followed-pages";
import { RUNS_LIGHT } from "./engine-routines";
import { ROUTINES_KEY } from "./routines";

const TEAMMATES_KEY = ["teammates"] as const;
const TEAMMATE_TEMPLATES_KEY = ["teammates", "templates"] as const;
const TEAMMATE_ATTENTION_KEY = ["teammate-attention"] as const;
const teammateKey = (id: string) => ["teammates", "one", id] as const;
const teammateMemoriesKey = (id: string) => ["teammates", "memories", id] as const;
const teammateRoutinesKey = (id: string) => ["teammates", "routines", id] as const;
const teammateSkillsKey = (id: string) => ["teammates", "skills", id] as const;
const teammateCodeSessionsKey = (id: string) => ["teammates", "code-sessions", id] as const;
const teammateOutcomeKey = (id: string) => ["teammates", "outcome", id] as const;

export function teammateTemplatesQuery(engine: EngineClient) {
  return {
    queryKey: TEAMMATE_TEMPLATES_KEY,
    queryFn: async (): Promise<TeammateTemplatesResult> =>
      await engine.request("teammate.templates", {}),
    ...followed(["connections"]),
  };
}

export function invalidateTeammates(queries: QueryClient, teammateId?: string | null): void {
  void queries.invalidateQueries({ queryKey: TEAMMATES_KEY });
  void queries.invalidateQueries({ queryKey: TEAMMATE_ATTENTION_KEY });
  void queries.invalidateQueries({ queryKey: ROUTINES_KEY });
  void queries.invalidateQueries({ queryKey: ["code_session.list"] });
  if (teammateId) {
    void queries.invalidateQueries({ queryKey: teammateKey(teammateId) });
    void queries.invalidateQueries({ queryKey: teammateMemoriesKey(teammateId) });
    void queries.invalidateQueries({ queryKey: teammateRoutinesKey(teammateId) });
    void queries.invalidateQueries({ queryKey: teammateSkillsKey(teammateId) });
    void queries.invalidateQueries({ queryKey: teammateCodeSessionsKey(teammateId) });
    void queries.invalidateQueries({ queryKey: teammateOutcomeKey(teammateId) });
  }
}

/** Refreshes Teammate queries and session list whenever the engine emits `teammate.changed`. */
export function useReadTeammatesOnChange(
  engine: EngineClient,
  queries: QueryClient,
  onRefreshSessions?: () => void,
): void {
  useEffect(
    () =>
      engine.onProfileEvent("teammate.changed", (event) => {
        invalidateTeammates(queries, event.payload.teammate_id);
        onRefreshSessions?.();
      }),
    [engine, queries, onRefreshSessions],
  );
}

/** Active persistent Teammates ordered with Primary first, then pinned, then recency/name. */
export function useTeammates(options?: { includeHidden?: boolean }) {
  const engine = useEngine();
  const includeHidden = options?.includeHidden ?? false;
  return useQuery<TeammateView[]>({
    queryKey: [...TEAMMATES_KEY, includeHidden ? "all" : "visible"],
    queryFn: async () =>
      (await engine.request("teammate.list", { include_hidden: includeHidden })).teammates,
    ...followed(["chats", "routines", "approvals"]),
  });
}

/** Lookup a Teammate by its dedicated session id from the cached roster. */
export function useTeammateBySession(sessionId: string | null): TeammateView | null {
  const { data } = useTeammates({ includeHidden: true });
  if (!sessionId || !data) return null;
  return data.find((member) => member.session_id === sessionId) ?? null;
}

export function useTeammateMemories(teammateId: string | null, kind?: TeammateMemoryKind | null) {
  const engine = useEngine();
  return useQuery<TeammateMemoryView[]>({
    queryKey: teammateId
      ? [...teammateMemoriesKey(teammateId), kind ?? "all"]
      : ["teammates", "memories", "none"],
    queryFn: async () => {
      if (!teammateId) return [];
      return (
        await engine.request("teammate.memories", {
          id: teammateId,
          ...(kind ? { kind } : {}),
        })
      ).memories;
    },
    enabled: teammateId !== null,
    staleTime: 15_000,
  });
}

export function useTeammateRoutines(teammateId: string | null) {
  const engine = useEngine();
  return useQuery<RoutineView[]>({
    queryKey: ["teammates", "routines", teammateId ?? "none"],
    queryFn: async () => {
      if (!teammateId) return [];
      return (
        await engine.requestNewer(
          "routine.list",
          { ...RUNS_LIGHT, teammate_id: teammateId, runs: "newest" },
          { ...RUNS_LIGHT, teammate_id: teammateId },
        )
      ).routines;
    },
    enabled: teammateId !== null,
    ...followed("routines"),
  });
}

export function useTeammateAttention(teammateId?: string | null) {
  const engine = useEngine();
  return useQuery<TeammateAttentionItem[]>({
    queryKey: [...TEAMMATE_ATTENTION_KEY, teammateId ?? "all"],
    queryFn: async () =>
      (
        await engine.request("teammate.attention", {
          ...(teammateId ? { teammate_id: teammateId } : {}),
        })
      ).items,
    ...followed(["approvals", "cards"]),
  });
}

export function useCreateTeammate() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (params: Omit<TeammateCreateParams, "request_key">) =>
      answerOf(await engine.once("teammate.create", params)).teammate,
    onSuccess: (created) => invalidateTeammates(queries, created.id),
  });
}

export function useUpdateTeammate() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (params: Omit<TeammateUpdateParams, "request_key">) =>
      answerOf(await engine.once("teammate.update", params)).teammate,
    onSuccess: (updated) => invalidateTeammates(queries, updated.id),
  });
}

export function useSetPrimaryTeammate() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      answerOf(await engine.once("teammate.set_primary", { id })).teammate,
    onSuccess: (updated) => invalidateTeammates(queries, updated.id),
  });
}

export function useResetTeammate() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      answerOf(await engine.once("teammate.reset", { id })).teammate,
    onSuccess: (updated) => invalidateTeammates(queries, updated.id),
  });
}

export function useDeleteTeammate() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      answerOf(await engine.once("teammate.delete", { id })).deleted_id,
    onSuccess: () => invalidateTeammates(queries),
  });
}

/** Fires an idempotent greeting turn once when the user opens an empty Primary teammate. */
export function useKickstartPrimaryOnOpen(teammate: TeammateView | null, ready: boolean): void {
  const engine = useEngine();
  const startedRef = useRef<Set<string>>(new Set());
  const teammateId = teammate?.is_primary ? teammate.id : null;
  useEffect(() => {
    if (!teammateId || !ready || startedRef.current.has(teammateId)) return;
    startedRef.current.add(teammateId);
    void engine.once("teammate.kickstart", { id: teammateId }).catch(() => {
      startedRef.current.delete(teammateId);
    });
  }, [engine, teammateId, ready]);
}

export function useWriteTeammateMemory() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      teammate_id: string;
      fact: string;
      kind?: TeammateMemoryKind;
      memory_id?: string | null;
    }) => answerOf(await engine.once("teammate.memory_write", params)).memory,
    onSuccess: (_memory, vars) => invalidateTeammates(queries, vars.teammate_id),
  });
}

export function useDeleteTeammateMemory() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (params: { teammate_id: string; memory_id: string }) =>
      answerOf(await engine.once("teammate.memory_delete", params)).deleted,
    onSuccess: (_deleted, vars) => invalidateTeammates(queries, vars.teammate_id),
  });
}

export function useTeammateTemplates() {
  const engine = useEngine();
  return useQuery<TeammateTemplatesResult>(teammateTemplatesQuery(engine));
}

export function useTeammateTemplate(slug: string | null) {
  const engine = useEngine();
  return useQuery<TeammateTemplateDetailView | null>({
    queryKey: ["teammates", "template", slug ?? "none"],
    queryFn: async () => {
      if (!slug) return null;
      return (await engine.request("teammate.template_get", { slug })).template;
    },
    enabled: slug !== null,
    staleTime: 60_000,
  });
}

export function useCreateTeammateFromTemplate() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (params: { slug: string; kickstart?: boolean }) =>
      answerOf(await engine.once("teammate.create_from_template", params)).teammate,
    onSuccess: (created) => invalidateTeammates(queries, created.id),
  });
}

export function useTeammateSkills(teammateId: string | null) {
  const engine = useEngine();
  return useQuery<TeammateSkillView[]>({
    queryKey: teammateId ? teammateSkillsKey(teammateId) : ["teammates", "skills", "none"],
    queryFn: async () => {
      if (!teammateId) return [];
      return (await engine.request("teammate.skills", { id: teammateId })).skills;
    },
    enabled: teammateId !== null,
    staleTime: 15_000,
  });
}

export function useTeammateCodeSessions(teammateId: string | null) {
  const engine = useEngine();
  return useQuery<TeammateCodeSessionCard[]>({
    queryKey: ["teammates", "code-sessions", teammateId ?? "none"],
    queryFn: async () => {
      if (!teammateId) return [];
      return (await engine.request("teammate.code_sessions", { teammate_id: teammateId })).sessions;
    },
    enabled: teammateId !== null,
    ...followed(["chats"]),
  });
}

export function useTeammateOutcome(teammateId: string | null) {
  const engine = useEngine();
  return useQuery<TeammateOutcomeGetResult>({
    queryKey: ["teammates", "outcome", teammateId ?? "none"],
    queryFn: async () => {
      if (!teammateId) return { outcome: null, recent: [], cards: [] };
      return await engine.request("teammate.outcome_get", { teammate_id: teammateId });
    },
    enabled: teammateId !== null,
    ...followed(["chats", "routines"]),
  });
}

export function useStartTeammateOutcome() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (params: { teammate_id: string; goal: string }) =>
      answerOf(await engine.once("teammate.outcome_start", params)),
    onSuccess: (_result, vars) => invalidateTeammates(queries, vars.teammate_id),
  });
}

export function useAnswerOutcomeMetric() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (params: { outcome_id: string; answer: OutcomeMetricAnswer }) =>
      answerOf(await engine.once("teammate.outcome_answer_metric", params)),
    onSuccess: (res) => invalidateTeammates(queries, res.outcome.teammate_id),
  });
}

export function useDecideOutcomePlan() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      outcome_id: string;
      revision: number;
      decision: OutcomePlanDecision;
      budget_period?: OutcomeBudgetPeriod | null;
      budget_usd?: number | null;
    }) => answerOf(await engine.once("teammate.outcome_decide_plan", params)),
    onSuccess: (res) => invalidateTeammates(queries, res.outcome.teammate_id),
  });
}

export function useUpdateOutcomeBudget() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (params: {
      outcome_id: string;
      budget_period: OutcomeBudgetPeriod;
      budget_usd?: number | null;
    }) => answerOf(await engine.once("teammate.outcome_update_budget", params)),
    onSuccess: (res) => invalidateTeammates(queries, res.outcome.teammate_id),
  });
}

export function useStopTeammateOutcome() {
  const engine = useEngine();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (params: { outcome_id: string; mode: OutcomeEndMode }) =>
      answerOf(await engine.once("teammate.outcome_stop", params)),
    onSuccess: (res) => invalidateTeammates(queries, res.outcome.teammate_id),
  });
}
