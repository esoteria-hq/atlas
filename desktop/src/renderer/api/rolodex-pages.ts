// The Rolodex's pages from the engine: the list, Find, a page whole, a source note, History and
// undo.
import { answerOf } from "../../shared/engine-client";
import {
  infiniteQueryOptions,
  keepPreviousData,
  type QueryClient,
  queryOptions,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type {
  ListTab,
  RolodexChange,
  RolodexCreateParams,
  RolodexCreateResult,
  RolodexMergeParams,
  RolodexMergeResult,
  RolodexPage,
  RolodexPagesParams,
  RolodexPagesResult,
} from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { defineEngineApi, useEngineApi } from "./engine-api";
import { followed } from "./followed-pages";
import { kept } from "./page-copy";
import type { PeopleRead } from "./people";
import { rolodexSources } from "./rolodex";

export type {
  ListTab,
  PageDeal,
  PageLink,
  PageOwed,
  PagePerson,
  ReachEntry,
  RolodexChange,
  RolodexCreateParams,
  RolodexCreateResult,
  RolodexFillStopped,
  RolodexFirstFill,
  RolodexMergeParams,
  RolodexMergeResult,
  RolodexPage,
  RolodexPageEntry,
  RolodexPagesResult,
} from "../../contract/generated";

/** The Rolodex's reads (the people, its pages, a page, a source note, History), for what changes
 * them to read again. */
export const PEOPLE_KEY = ["people"] as const;

/** Reads everything about the user's people again. */
export function readPeopleAgain(queries: QueryClient): void {
  void queries.invalidateQueries({ queryKey: PEOPLE_KEY });
}

export interface RolodexApi {
  /** The people a calendar's guests are (each an address or a name as it lists them), one record
   * each, as the pages that name people (the Calendar, a meeting) read them. */
  people(named: readonly string[]): Promise<PeopleRead>;
  /** A screen of the Rolodex's pages with their top blocks (one list's rows, those holding words,
   * or the people guests are), every list's count, how far the first fill has read, and who is
   * within reach. */
  rolodexPages(asked: RolodexPagesParams): Promise<RolodexPagesResult>;
  /** One page whole; null when none is at the path or holds the handle. */
  rolodexPage(ref: PageRef): Promise<RolodexPage | null>;
  /** A source note's markdown (its path starts `raw/`); null when there is none. */
  rolodexSource(path: string): Promise<string | null>;
  /** A page's History, newest first. */
  rolodexHistory(path: string, skip?: number): Promise<RolodexChange[]>;
  /** Undoes one change; rejects with the engine's words when a later change touched its files. */
  rolodexUndo(change: string): Promise<RolodexChange>;
  /** Creates a person or company page directly in the Rolodex. */
  rolodexCreate(asked: CreateRolodexInput): Promise<RolodexCreateResult>;
  /** Merges a duplicate Rolodex page into the kept page atomically. */
  rolodexMerge(asked: MergeRolodexInput): Promise<RolodexMergeResult>;
}

/** A page named by its path in the folder, or found by a handle on it (an address, a phone). */
export type PageRef = { path: string } | { handle: string };

/** A page's path in the folder: `people/priya-shah.md`, `companies/northwind.md`,
 * `deals/northwind-pilot.md`, `topics/series-a-fundraise.md`. */
export const isPagePath = (id: string) => /^(people|companies|deals|topics)\/[^/]+\.md$/.test(id);

/** What a page's place in the window names: its path, else a handle the page holds. */
export const pageRefOf = (id: string): PageRef => (isPagePath(id) ? { path: id } : { handle: id });

/** The Rolodex's pages, asked of the engine. */
export function rolodexPageSources(engine: EngineClient): Omit<RolodexApi, "people"> {
  return {
    rolodexPages: (asked) => engine.request("rolodex.pages", asked),
    rolodexPage: async (ref) => (await engine.request("rolodex.page", ref)).page,
    rolodexSource: async (path) => (await engine.request("rolodex.source", { path })).text,
    rolodexHistory: async (path, skip = 0) =>
      (await engine.request("rolodex.history", { path, limit: HISTORY_PAGE, skip })).changes,
    rolodexUndo: async (change) =>
      (await engine.once("rolodex.undo", { change }).then(answerOf)).change,
    rolodexCreate: async (asked) => engine.once("rolodex.create", asked).then(answerOf),
    rolodexMerge: async (asked) => engine.once("rolodex.merge", asked).then(answerOf),
  };
}

export const rolodexApi = defineEngineApi<RolodexApi>("rolodex", (engine) => ({
  ...rolodexSources(engine),
  ...rolodexPageSources(engine),
}));

export function useRolodexApi(): RolodexApi {
  return useEngineApi(rolodexApi);
}

export const LIST_PAGE = 50;
export const REACH_SHOWN = 4;
export const FIND_MOST = 200;

type RolodexListResult = {
  [
    Key in keyof RolodexPagesResult as Key extends "find_complete" ? never : Key
  ]: RolodexPagesResult[Key];
};

export function useRolodexList(tab: ListTab) {
  return useInfiniteQuery({
    ...rolodexListQuery(useRolodexApi(), tab),
    placeholderData: keepPreviousData,
  });
}

/** The Rolodex's list, kept in the page copy and followed (pages.changed "rolodex"). */
export function rolodexListQuery(sources: Pick<RolodexApi, "rolodexPages">, tab: ListTab) {
  return infiniteQueryOptions({
    queryKey: [...PEOPLE_KEY, "pages", tab],
    queryFn: ({ pageParam }): Promise<RolodexListResult> =>
      sources.rolodexPages({
        tab,
        skip: pageParam,
        limit: LIST_PAGE,
        reach: pageParam === 0 ? REACH_SHOWN : 0,
      }),
    initialPageParam: 0,
    getNextPageParam: (last: RolodexListResult, read: RolodexListResult[]) =>
      last.more ? read.length * LIST_PAGE : undefined,
    ...followed("rolodex"),
  });
}

/** The pages holding `words`, best first, each saying the lists it shows on, with every list's
 * count of them; nothing is asked while `words` is empty. `keep` holds the last answer until the
 * next one comes, so a list suggested while the user types doesn't blink between keys. */
export function useRolodexFind(words: string, most = FIND_MOST, { keep = false } = {}) {
  return useQuery({
    ...rolodexFindQuery(useRolodexApi(), words, most),
    ...(keep ? { placeholderData: keepPreviousData } : {}),
  });
}

/** A Find's read, for a press that waits on its answer (`fetchQuery`) as `useRolodexFind` shows it. */
export function rolodexFindQuery(
  sources: Pick<RolodexApi, "rolodexPages">,
  words: string,
  most = FIND_MOST,
) {
  const asked = words.trim();
  return queryOptions({
    queryKey: [...PEOPLE_KEY, "find", asked, most],
    queryFn: () => sources.rolodexPages({ words: asked, limit: most }),
    enabled: asked !== "",
  });
}

/** A list's first `most` rows in its order, and how many it holds in all, for a board's shelf. */
export function useListRows(tab: ListTab, most: number) {
  const api = useRolodexApi();
  return useQuery({
    queryKey: [...PEOPLE_KEY, "rows", tab, most],
    queryFn: async () => {
      const read = await api.rolodexPages({ tab, limit: most });
      return { rows: read.pages, count: read.counts.find((c) => c.tab === tab)?.count ?? 0 };
    },
    ...followed("rolodex"),
  });
}

/** The person pages a calendar's guests are (each an address or a name as it lists them). */
export function useGuestPages(named: readonly string[]) {
  const api = useRolodexApi();
  const asked = [...new Set(named.map((guest) => guest.trim()).filter(Boolean))].sort();
  return useQuery({
    queryKey: [...PEOPLE_KEY, "guests", asked],
    queryFn: async () => (await api.rolodexPages({ named: asked })).pages,
    enabled: asked.length > 0,
    ...followed("rolodex"),
  });
}

/** Within reach whole, once the user asks for all `count` of it. */
export function useWithinReach(count: number, asked: boolean) {
  const api = useRolodexApi();
  return useQuery({
    queryKey: [...PEOPLE_KEY, "reach", count],
    queryFn: async () => (await api.rolodexPages({ reach: count, limit: 1 })).within_reach,
    enabled: asked,
  });
}

/** One page whole; null when no page is at the path or holds the handle. */
export function useRolodexPage(ref: PageRef | null) {
  return useQuery(rolodexPageQuery(useRolodexApi(), ref));
}

export function rolodexPageQuery(sources: Pick<RolodexApi, "rolodexPage">, ref: PageRef | null) {
  return queryOptions<RolodexPage | null>({
    queryKey: [...PEOPLE_KEY, "page", ref],
    queryFn: () => (ref ? sources.rolodexPage(ref) : Promise.resolve(null)),
    enabled: ref !== null,
    ...kept,
  });
}

/** A source note's markdown; null when there is none at the path. */
export function useSourceNote(path: string | null) {
  const api = useRolodexApi();
  return useQuery<string | null>({
    queryKey: [...PEOPLE_KEY, "source", path],
    queryFn: () => api.rolodexSource(path ?? ""),
    enabled: path !== null,
  });
}

export const HISTORY_PAGE = 50;

/** A page's changes, newest first, read `HISTORY_PAGE` at a time. */
export function useRolodexHistory(path: string | null) {
  const api = useRolodexApi();
  return useInfiniteQuery({
    queryKey: [...PEOPLE_KEY, "history", path],
    queryFn: ({ pageParam }) => api.rolodexHistory(path ?? "", pageParam),
    initialPageParam: 0,
    getNextPageParam: (last: RolodexChange[], read: RolodexChange[][]) =>
      last.length < HISTORY_PAGE ? undefined : read.flat().length,
    enabled: path !== null,
  });
}

/** Undoes one change; rejects with the engine's words when a later change touched its files. */
export function useUndoChange() {
  const api = useRolodexApi();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (change: string) => api.rolodexUndo(change),
    onSuccess: () => readPeopleAgain(queries),
  });
}

export type CreateRolodexInput = Omit<RolodexCreateParams, "request_key">;
export type MergeRolodexInput = Omit<RolodexMergeParams, "request_key">;

/** Creates a person or company page directly in the Rolodex. */
export function useCreateRolodexPage() {
  const api = useRolodexApi();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (asked: CreateRolodexInput) => api.rolodexCreate(asked),
    onSuccess: () => readPeopleAgain(queries),
  });
}

/** Merges a duplicate page into the kept page atomically, rewriting incoming links. */
export function useMergeRolodexPages() {
  const api = useRolodexApi();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (asked: MergeRolodexInput) => api.rolodexMerge(asked),
    onSuccess: () => readPeopleAgain(queries),
  });
}
