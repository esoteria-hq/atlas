// Drawing Make's sites shelf and view in a test (FIX-SPEC-CODING-1): the jobs across chats answered
// by the typed fixture or a refusal, the engine's job work answered from the fixture's summaries
// (held until a test lets it go, refused, or given more of the work), and a picture's bytes given or
// refused.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import type { CodingJobCard, CodingJobWorkResult } from "../../src/contract/generated";
import { readCodingJobsAcrossChatsWith } from "../../src/renderer/api/coding-jobs";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { type AtlasSources, SourcesContext } from "../../src/renderer/api/sources";
import { createNavigator, type Navigator, NavigatorContext } from "../../src/renderer/store/nav";

// tests/outside_words.json lists more words for the sites; without it, only these.
const LISTS = join(__dirname, "../../../tests/outside_words.json");
const LISTED = existsSync(LISTS)
  ? (JSON.parse(readFileSync(LISTS, "utf8")) as { words: { sites: string[] } }).words.sites
  : [];

/** C1-R7's words no string of the sites may say. */
export const BANNED = new RegExp(
  `\\b(${["coding", "code", "repo", "repository", "branch", "PR", "pull request", "commits?", "merge", "deploy", "live", "host", "claude", "codex", "copilot", ...LISTED].join("|")})\\b`,
  "i",
);

/** How the engine answers a job's work: `held` until it settles, `refused` for these ids, and
 * `works` for more of a job's work than its summary (its card's fields, its entries, its commits). */
export interface JobWork {
  held?: Promise<unknown>;
  refused?: readonly string[];
  works?: Record<
    string,
    Partial<Omit<CodingJobWorkResult, "card">> & { card?: Partial<CodingJobCard> }
  >;
}

/** The engine's reads, counted: `coding_job.work` answers each job's summary from `summaries`. */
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

/** Sources whose `fileBytes` gives four bytes, or refuses with `bytes` false; reads counted. */
export function pictureSources(bytes = true) {
  const asked: string[] = [];
  const sources = new Proxy(
    {},
    {
      get: (_, name: string) => async (id: string) => {
        asked.push(`${name}:${id}`);
        if (name === "fileBytes") {
          if (!bytes) throw new Error("no bytes");
          return new Uint8Array([137, 80, 78, 71]);
        }
        return null;
      },
    },
  ) as AtlasSources;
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
    sources?: AtlasSources;
    navigator?: Navigator;
    work?: JobWork;
  } = {},
) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const { engine, reads } = fakeJobEngine(summaries, work);
  const drawn = render(
    <QueryClientProvider client={client}>
      <EngineContext value={engine as never}>
        <SourcesContext value={sources}>
          <NavigatorContext value={navigator}>{node}</NavigatorContext>
        </SourcesContext>
      </EngineContext>
    </QueryClientProvider>,
  );
  return { ...drawn, reads, client, navigator };
}

/** Whether anything matching `selector` was ever in `container`, from now on: what is there now and
 * everything added under it since, however briefly. */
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

/** A promise a test lets go of when it chooses. */
export function gate(): { held: Promise<void>; release: () => void } {
  let release = () => {};
  const held = new Promise<void>((done) => {
    release = done;
  });
  return { held, release };
}
