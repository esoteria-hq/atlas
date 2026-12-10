// Drawing Make's sites shelf and view in a test.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import type { CodingJobCard, CodingJobWorkResult } from "../../src/contract/generated";
import { readCodingJobsAcrossChatsWith } from "../../src/renderer/api/coding-jobs";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { createNavigator, type Navigator, NavigatorContext } from "../../src/renderer/store/nav";
import type { EngineClient } from "../../src/shared/engine-client";
import { applyTestSources, installNullSources, type TestSourcePatch } from "./test-sources";

const LISTS = join(__dirname, "../../../tests/outside_words.json");
const LISTED = existsSync(LISTS)
  ? (JSON.parse(readFileSync(LISTS, "utf8")) as { words: { sites: string[] } }).words.sites
  : [];

export const BANNED = new RegExp(
  `\\b(${["coding", "code", "repo", "repository", "branch", "PR", "pull request", "commits?", "merge", "deploy", "live", "host", "claude", "codex", "copilot", ...LISTED].join("|")})\\b`,
  "i",
);

/**
 * `held` until it settles, `refused` for these ids, and `works` for more of a job's work than its
 * summary.
 */
export interface JobWork {
  held?: Promise<unknown>;
  refused?: readonly string[];
  works?: Record<
    string,
    Partial<Omit<CodingJobWorkResult, "card">> & { card?: Partial<CodingJobCard> }
  >;
}

export function fakeJobEngine(summaries: Record<string, string> = {}, work: JobWork = {}) {
  const reads: string[] = [];
  const engine = {
    state: "open",
    request: async (method: string, params: { job_id?: string }) => {
      reads.push(`${method}:${params.job_id ?? ""}`);
      if (method === "coding_job.work") {
        const id = params.job_id ?? "";
        if (work.held) await work.held;
        if (work.refused?.includes(id)) throw new Error("Atlas couldn't read that job's work.");
        const { card: more, ...rest } = work.works?.[id] ?? {};
        const card: CodingJobCard = {
          id,
          session_id: `chat-${id}`,
          title: `Asked ${id}`,
          agent: "atlas",
          where: "cloud_computer",
          project: "",
          state: "done",
          started_at: 0,
          ...more,
        };
        return { card, entries: [], summary: summaries[id] ?? null, ...rest };
      }
      throw new Error(`no ${method}`);
    },
  };
  return { engine, reads };
}

/** `fileBytes` gives four bytes, or refuses with `bytes` false; reads counted. */
export function pictureSources(bytes = true) {
  const asked: string[] = [];
  const sources: TestSourcePatch = {
    fileBytes: async (id) => {
      asked.push(`fileBytes:${id}`);
      if (!bytes) throw new Error("no bytes");
      return new Uint8Array([137, 80, 78, 71]);
    },
  };
  return { sources, asked };
}

/** Answers the jobs across chats with `cards`, or refuses with `refuse`; `null` lets them go. */
export function acrossChats(cards: readonly CodingJobCard[] | null, refuse = false) {
  readCodingJobsAcrossChatsWith(
    cards === null && !refuse
      ? null
      : async () => {
          if (refuse) throw new Error("refused");
          return structuredClone([...(cards ?? [])]);
        },
  );
}

export function drawSites(
  node: ReactNode,
  {
    summaries = {},
    sources = pictureSources().sources,
    navigator = createNavigator(),
    work = {},
  }: {
    summaries?: Record<string, string>;
    sources?: TestSourcePatch;
    navigator?: Navigator;
    work?: JobWork;
  } = {},
) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const { engine, reads } = fakeJobEngine(summaries, work);
  installNullSources(engine as unknown as EngineClient);
  applyTestSources(engine as unknown as EngineClient, sources);
  const drawn = render(
    <QueryClientProvider client={client}>
      <EngineContext value={engine as never}>
        <NavigatorContext value={navigator}>{node}</NavigatorContext>
      </EngineContext>
    </QueryClientProvider>,
  );
  return { ...drawn, reads, client, navigator };
}

/** Whether anything matching `selector` was ever in `container` from now on, however briefly. */
export function everDrawn(container: Element, selector: string): () => boolean {
  let seen = container.querySelector(selector) !== null;
  const look = (records: MutationRecord[]) => {
    for (const record of records)
      for (const node of record.addedNodes)
        if (node instanceof Element && (node.matches(selector) || node.querySelector(selector)))
          seen = true;
  };
  const watch = new MutationObserver(look);
  watch.observe(container, { childList: true, subtree: true });
  return () => {
    look(watch.takeRecords());
    return seen;
  };
}

export function gate(): { held: Promise<void>; release: () => void } {
  let release = () => {};
  const held = new Promise<void>((done) => {
    release = done;
  });
  return { held, release };
}
