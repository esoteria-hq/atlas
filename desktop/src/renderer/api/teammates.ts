// Persistent Teammates: roster, profiles, private memories, routines, attention, and live changes.
import { useEffect, useRef } from "react";
import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  RoutineView,
  TeammateAttentionItem,
  TeammateCreateParams,
  TeammateMemoryKind,
  TeammateMemoryView,
  TeammateUpdateParams,
  TeammateView,
} from "../../contract/generated";
import { answerOf, type EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { followed } from "./followed-pages";
import { ROUTINES_KEY } from "./routines";

const TEAMMATES_KEY = ["teammates"] as const;
const TEAMMATE_ATTENTION_KEY = ["teammate-attention"] as const;
const teammateKey = (id: string) => ["teammates", "one", id] as const;
const teammateMemoriesKey = (id: string) => ["teammates", "memories", id] as const;
const teammateRoutinesKey = (id: string) => ["teammates", "routines", id] as const;

export function invalidateTeammates(queries: QueryClient, teammateId?: string | null): void {
  void queries.invalidateQueries({ queryKey: TEAMMATES_KEY });
  void queries.invalidateQueries({ queryKey: TEAMMATE_ATTENTION_KEY });
  void queries.invalidateQueries({ queryKey: ROUTINES_KEY });
  if (teammateId) {
    void queries.invalidateQueries({ queryKey: teammateKey(teammateId) });
    void queries.invalidateQueries({ queryKey: teammateMemoriesKey(teammateId) });
    void queries.invalidateQueries({ queryKey: teammateRoutinesKey(teammateId) });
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
    staleTime: 30_000,
    ...followed,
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
    ...followed,
  });
}

export function useTeammateRoutines(teammateId: string | null) {
  const engine = useEngine();
  return useQuery<RoutineView[]>({
    queryKey: teammateId ? teammateRoutinesKey(teammateId) : ["teammates", "routines", "none"],
    queryFn: async () => {
      if (!teammateId) return [];
      return (
        await engine.request("routine.list", {
          teammate_id: teammateId,
          run_results: false,
          run_words: "start",
        })
      ).routines;
    },
    enabled: teammateId !== null,
    staleTime: 15_000,
    ...followed,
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
    staleTime: 15_000,
    ...followed,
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
