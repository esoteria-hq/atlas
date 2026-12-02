// A chat's coding jobs (GLOSSARY: Coding job), read with `coding_job.list` and kept live by
// `coding_job.card`, which a message of Atlas's shows by id (SendToUser `coding_jobs`): never an
// asked card, so a job starting or working never puts its launch under the run going. And a job's
// own work for its view (`coding_job.work`), read again every few seconds while it runs.
import { useQuery } from "@tanstack/react-query";
import type { CodingJobCard, CodingJobListParams, CodingJobState } from "../../contract/generated";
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

/** How often a running job's work is read again for its view. */
const WORK_READ_EVERY_MS = 3000;

/** A job's own work for its view: read when it opens, and again every few seconds while the job
 * is under way, so its steps show as it takes them. */
export function useCodingJobWork(jobId: string) {
  const engine = useEngine();
  return useQuery({
    queryKey: ["coding-job-work", jobId],
    queryFn: () => engine.request("coding_job.work", { job_id: jobId }),
    refetchInterval: (query) => {
      const state = query.state.data?.card.state;
      return state && UNDER_WAY.has(state) ? WORK_READ_EVERY_MS : false;
    },
  });
}

/** Whether `coding_job.list` may be called with no chat id, by the generated contract: false today
 * (it takes `session_id`; V79). When the contract lets the chat id go, this type turns true and the
 * constant below stops compiling until it is set to match: the read can never run on a guess. */
type ListsAcrossChats = Record<string, never> extends CodingJobListParams ? true : false;
const LISTS_ACROSS_CHATS: ListsAcrossChats = false;

/** Every chat's jobs, read another way where the engine's list cannot be: the preview's scenes and
 * the tests (FIX-SPEC-CODING-1: the shelf and the view are seen from a fixture). Never set in the
 * app. */
let acrossChatsReader: (() => Promise<CodingJobCard[]>) | null = null;

/** Lets the preview or a test answer the jobs across chats; `null` puts the engine back. */
export function readCodingJobsAcrossChatsWith(reader: (() => Promise<CodingJobCard[]>) | null) {
  acrossChatsReader = reader;
}

export const ALL_CODING_JOBS_KEY = ["coding-jobs", "all"] as const;

/** The jobs across chats, or `null` when there is no way to read them or the read fails. When the
 * contract allows it (`LISTS_ACROSS_CHATS`), the engine's own list is read here. */
async function readAcrossChats(): Promise<CodingJobCard[] | null> {
  if (!acrossChatsReader) return null;
  const read = await attempt(acrossChatsReader());
  return read.ok ? read.value : null;
}

/** Every chat's coding jobs (Make's `Sites and apps`, FIX-SPEC-CODING-1 C1-R4), or `null`. It fails
 * closed (RULINGS-V1-V2 N-5, condition 4): `null` while the contract does not let the list be read
 * across chats, and `null` when the engine refuses or errs; it shows no error and never retries. */
export function useAllCodingJobs(): CodingJobCard[] | null {
  const read = useQuery({
    queryKey: ALL_CODING_JOBS_KEY,
    enabled: LISTS_ACROSS_CHATS || acrossChatsReader !== null,
    queryFn: readAcrossChats,
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: 60_000,
  });
  return read.data ?? null;
}
