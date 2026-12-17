// A chat's coding jobs, read with `coding_job.list` and kept live by
// `coding_job.card`, which a message of Atlas's shows by id (SendToUser `coding_jobs`): never an
// asked card, so a job starting or working never puts its launch under the run going. A job's
// own work (`coding_job.work`) updates immediately on `coding_job.progress` events with a slow
// fallback refetch while under way.
import { type QueryClient, queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type {
  CodingJobCard,
  CodingJobFilesParams,
  CodingJobGitActionParams,
  CodingJobHandoffParams,
  CodingJobListParams,
  CodingJobPermissionReplyParams,
  CodingJobStartDirectParams,
  CodingJobState,
  CodingJobWorkResult,
} from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { AlreadyDone } from "../../shared/engine-client";
import { type LiveCardFacts, useKeepLiveCard, useLiveCards } from "./asked-cards";
import { attempt } from "../lib/attempt";
import { useEngine } from "./engine-context";

const CODING_JOB_CARDS: LiveCardFacts<CodingJobCard> = {
  key: "coding-job-cards",
  list: async (engine, sessionId) =>
    (await engine.request("coding_job.list", { session_id: sessionId })).cards,
  event: "coding_job.card",
  of: (event) => (event.type === "coding_job.card" ? event.payload.card : null),
};

/** The states a job is still under way in: Stop still ends it, and its work still moves. */
export const UNDER_WAY: ReadonlySet<CodingJobState> = new Set(["waiting", "starting", "working"]);

/** The chat's coding jobs, oldest first, with a read again for a job a message names that the
 * list doesn't have yet (one the chat began watching since it was read). */
export const useCodingJobCards = (sessionId: string | null) =>
  useLiveCards(CODING_JOB_CARDS, sessionId);

/** Puts a job's card, as a Stop's answer carried it, in place of the one its chat holds. */
export const useKeepCodingJob = () => useKeepLiveCard(CODING_JOB_CARDS);

export const codingJobWorkKey = (jobId: string) => ["coding-job-work", jobId] as const;

const WORK_FALLBACK_MS = 10_000;

/** A job's own work for its view: read when it opens, updated immediately on live
 * `coding_job.progress` and `coding_job.card` events, with a slow 10s fallback while under way. */
export function useCodingJobWork(jobId: string) {
  const engine = useEngine();
  const queries = useQueryClient();
  useEffect(() => {
    const stopEvent =
      typeof engine.onEvent === "function"
        ? engine.onEvent((event) => {
            if (event.type === "coding_job.progress" && event.payload.job_id === jobId) {
              const payload = event.payload;
              queries.setQueryData<CodingJobWorkResult>(codingJobWorkKey(jobId), (prev) => {
                if (!prev) return prev;
                return {
                  ...prev,
                  entries: payload.entries ?? prev.entries,
                  ...(payload.cut !== undefined ? { cut: payload.cut } : {}),
                  ...(payload.pending_permission !== undefined
                    ? { pending_permission: payload.pending_permission }
                    : {}),
                  card:
                    payload.changes !== undefined
                      ? { ...prev.card, changes: payload.changes }
                      : prev.card,
                };
              });
              return;
            }
            if (event.type === "coding_job.card" && event.payload.card.id === jobId) {
              const nextCard = event.payload.card;
              queries.setQueryData<CodingJobWorkResult>(codingJobWorkKey(jobId), (prev) =>
                prev ? { ...prev, card: nextCard } : prev,
              );
            }
          })
        : () => undefined;
    const stopState =
      typeof engine.onState === "function"
        ? engine.onState((state) => {
            if (state === "open")
              void queries.invalidateQueries({ queryKey: codingJobWorkKey(jobId) });
          })
        : () => undefined;
    return () => {
      stopEvent();
      stopState();
    };
  }, [engine, queries, jobId]);

  return useQuery({
    queryKey: codingJobWorkKey(jobId),
    queryFn: () => engine.request("coding_job.work", { job_id: jobId }),
    refetchInterval: (query) => {
      const state = query.state.data?.card.state;
      return state && UNDER_WAY.has(state) ? WORK_FALLBACK_MS : false;
    },
  });
}

/** Changed files and bounded unified diff for a coding job, read on demand when the Changes tab
 * is open. */
export function useCodingJobDiff(jobId: string, enabled: boolean, revision: string) {
  const engine = useEngine();
  return useQuery({
    queryKey: ["coding-job-diff", jobId, revision],
    enabled,
    queryFn: () => engine.request("coding_job.diff", { job_id: jobId }),
    staleTime: 10_000,
  });
}

export const CODING_PROJECTS_KEY = ["coding-projects"] as const;

/** Local project folders and picked GitHub repositories for the coding composer picker. */
export const codingProjectsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: CODING_PROJECTS_KEY,
    queryFn: () => engine.request("coding_job.projects", {}),
    staleTime: 30_000,
  });

/** Tracked files in a local project folder or active coding job for `@file` mentions. */
export const codingFilesQuery = (engine: EngineClient, params: CodingJobFilesParams) =>
  queryOptions({
    queryKey: [
      "coding-files",
      params.folder ?? null,
      params.job_id ?? null,
      params.query ?? "",
      params.limit ?? 40,
    ] as const,
    queryFn: () => engine.request("coding_job.files", params),
    staleTime: 15_000,
  });

function upsertCodingJobCard(queries: QueryClient, card: CodingJobCard): void {
  queries.setQueryData<CodingJobCard[]>(["coding-job-cards", card.session_id], (cards = []) =>
    cards.some((each) => each.id === card.id)
      ? cards.map((each) => (each.id === card.id ? card : each))
      : [...cards, card],
  );
  queries.setQueryData<CodingJobCard[] | null>(ALL_CODING_JOBS_KEY, (cards) => {
    if (!cards) return [card];
    return cards.some((each) => each.id === card.id)
      ? cards.map((each) => (each.id === card.id ? card : each))
      : [card, ...cards];
  });
}

/** Direct coding RPC mutations for composer launch, harness handoff, live permission replies,
 * and diff review git/editor actions. */
export function useCodingDirectActions() {
  const engine = useEngine();
  const queries = useQueryClient();
  return {
    async startDirect(params: CodingJobStartDirectParams) {
      const res = await engine.once("coding_job.start_direct", params);
      if (!(res instanceof AlreadyDone)) {
        upsertCodingJobCard(queries, res.card);
      }
      return res;
    },
    async handoff(params: CodingJobHandoffParams) {
      const res = await engine.once("coding_job.handoff", params);
      if (!(res instanceof AlreadyDone)) {
        upsertCodingJobCard(queries, res.card);
      }
      return res;
    },
    async replyPermission(params: CodingJobPermissionReplyParams) {
      const res = await engine.once("coding_job.permission_reply", params);
      if (!(res instanceof AlreadyDone) && res.accepted) {
        queries.setQueryData<CodingJobWorkResult>(codingJobWorkKey(params.job_id), (prev) =>
          prev && prev.pending_permission?.request_id === params.request_id
            ? { ...prev, pending_permission: null }
            : prev,
        );
      }
      return res;
    },
    async gitAction(params: CodingJobGitActionParams) {
      const res = await engine.once("coding_job.git_action", params);
      if (!(res instanceof AlreadyDone) && res.ok) {
        void queries.invalidateQueries({ queryKey: ["coding-job-diff", params.job_id] });
        void queries.invalidateQueries({ queryKey: codingJobWorkKey(params.job_id) });
      }
      return res;
    },
  };
}

/** Whether `coding_job.list` may be called with no chat id, by the generated contract: when it may,
 * this type turns true and the constant below stops compiling until it is set to match. */
type ListsAcrossChats = Record<string, never> extends CodingJobListParams ? true : false;
const LISTS_ACROSS_CHATS: ListsAcrossChats = true;

let acrossChatsReader: (() => Promise<CodingJobCard[]>) | null = null;

/** Lets the preview or a test answer the jobs across chats; `null` puts the engine back. */
export function readCodingJobsAcrossChatsWith(reader: (() => Promise<CodingJobCard[]>) | null) {
  acrossChatsReader = reader;
}

export const ALL_CODING_JOBS_KEY = ["coding-jobs", "all"] as const;

/** Every chat's coding jobs, or `null` when the engine refuses or errs; it shows no error and
 * never retries. */
export function useAllCodingJobs(): CodingJobCard[] | null {
  const engine = useEngine();
  const queries = useQueryClient();
  const read = useQuery({
    queryKey: ALL_CODING_JOBS_KEY,
    enabled: LISTS_ACROSS_CHATS || acrossChatsReader !== null,
    queryFn: async (): Promise<CodingJobCard[] | null> => {
      const result = await attempt(
        acrossChatsReader
          ? acrossChatsReader()
          : engine.request("coding_job.list", {}).then((res) => res.cards),
      );
      return result.ok ? result.value : null;
    },
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: 60_000,
  });
  useEffect(() => {
    if (typeof engine.onEvent !== "function") return;
    return engine.onEvent((event) => {
      if (event.type === "coding_job.card") {
        upsertCodingJobCard(queries, event.payload.card);
      }
    });
  }, [engine, queries]);
  return read.data ?? null;
}
