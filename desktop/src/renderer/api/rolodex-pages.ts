// The Rolodex's pages from the engine (.scratch/rolodex-wiki/spec.md, The app): the list a screen
// at a time, one tab's rows with every tab's count, how far the first fill has read and who is
// within reach, a Find's pages, and a board's first rows of a list (rolodex.pages), one
// page whole (rolodex.page, by its path or by a handle on it), a source note (rolodex.source), a
// page's History (rolodex.history, fifty changes at a time) and undoing one change (rolodex.undo). Every read is under
// PEOPLE_KEY, so rolodex.changed reads it again.
import { answerOf } from "../../shared/engine-client";
import {
  infiniteQueryOptions,
  keepPreviousData,
  queryOptions,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type {
  ListTab,
  RolodexChange,
  RolodexPage,
  RolodexPagesResult,
} from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { followed } from "./followed-pages";
import { kept } from "./page-copy";
import { PEOPLE_KEY, readPeopleAgain } from "./people";
import { type AtlasSources, useSources } from "./sources";

export type {
  ListTab,
  PageDeal,
  PageLink,
  PageOwed,
  PagePerson,
  ReachEntry,
  RolodexChange,
  RolodexFillStopped,
  RolodexFirstFill,
  RolodexPage,
  RolodexPageEntry,
  RolodexPagesResult,
} from "../../contract/generated";

/** The reads and the undo the engine serves for the Rolodex's pages. */
export type RolodexPages =
  "rolodexPages" | "rolodexPage" | "rolodexSource" | "rolodexHistory" | "rolodexUndo";

/** A page named by its path in the folder, or found by a handle on it (an address, a phone). */
export type PageRef = { path: string } | { handle: string };

/** A page's path in the folder: `people/priya-shah.md`, `companies/northwind.md`,
 * `deals/northwind-pilot.md`, `topics/series-a-fundraise.md`. */
export const isPagePath = (id: string) => /^(people|companies|deals|topics)\/[^/]+\.md$/.test(id);

/** What a page's place in the window names: its path, else a handle the page holds. */
export const pageRefOf = (id: string): PageRef => (isPagePath(id) ? { path: id } : { handle: id });

/** The Rolodex's pages, asked of the engine. */
export function rolodexPageSources(engine: EngineClient): Pick<AtlasSources, RolodexPages> {
  return {
    rolodexPages: (asked) => engine.request("rolodex.pages", asked),
    rolodexPage: async (ref) => (await engine.request("rolodex.page", ref)).page,
    rolodexSource: async (path) => (await engine.request("rolodex.source", { path })).text,
    rolodexHistory: async (path, skip = 0) =>
      (await engine.request("rolodex.history", { path, limit: HISTORY_PAGE, skip })).changes,
    rolodexUndo: async (change) =>
      (await engine.once("rolodex.undo", { change }).then(answerOf)).change,
  };
}

/** How many rows the Rolodex reads at a time, and how many of Within reach it shows first. */
export const LIST_PAGE = 50;
export const REACH_SHOWN = 4;
/** The most pages a Find answers. */
export const FIND_MOST = 200;

/** One list's rows, `LIST_PAGE` at a time in the list's order, the first read with Within reach's
 * first few; each read with every list's count and how far the first fill has read. */
export function useRolodexList(tab: ListTab) {
  // Another tab keeps the rows on screen until its own come.
  return useInfiniteQuery({
    ...rolodexListQuery(useSources(), tab),
    placeholderData: keepPreviousData,
  });
}

/** The Rolodex's list, kept in the page copy and followed (pages.changed "rolodex"). */
export function rolodexListQuery(sources: Pick<AtlasSources, "rolodexPages">, tab: ListTab) {
  return infiniteQueryOptions({
    queryKey: [...PEOPLE_KEY, "pages", tab],
    queryFn: ({ pageParam }) =>
      sources.rolodexPages({
        tab,
        skip: pageParam,
        limit: LIST_PAGE,
        reach: pageParam === 0 ? REACH_SHOWN : 0,
      }),
    initialPageParam: 0,
    getNextPageParam: (last: RolodexPagesResult, read: RolodexPagesResult[]) =>
      last.more ? read.length * LIST_PAGE : undefined,
    ...followed("rolodex"),
  });
}

/** The pages holding `words`, best first, each saying the lists it shows on, with every list's
 * count of them; nothing is asked while `words` is empty. `keep` holds the last answer until the
 * next one comes, so a list suggested while the user types doesn't blink between keys. */
export function useRolodexFind(words: string, most = FIND_MOST, { keep = false } = {}) {
  return useQuery({
    ...rolodexFindQuery(useSources(), words, most),
    placeholderData: keep ? keepPreviousData : undefined,
  });
}

/** A Find's read, for a press that waits on its answer (`fetchQuery`) as `useRolodexFind` shows it. */
export function rolodexFindQuery(
  sources: Pick<AtlasSources, "rolodexPages">,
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
  const sources = useSources();
  return useQuery({
    queryKey: [...PEOPLE_KEY, "rows", tab, most],
    queryFn: async () => {
      const read = await sources.rolodexPages({ tab, limit: most });
      return { rows: read.pages, count: read.counts.find((c) => c.tab === tab)?.count ?? 0 };
    },
    ...followed("rolodex"),
  });
}

/** The person pages a calendar's guests are (each an address or a name as it lists them). */
export function useGuestPages(named: readonly string[]) {
  const sources = useSources();
  const asked = [...new Set(named.map((guest) => guest.trim()).filter(Boolean))].sort();
  return useQuery({
    queryKey: [...PEOPLE_KEY, "guests", asked],
    queryFn: async () => (await sources.rolodexPages({ named: asked })).pages,
    enabled: asked.length > 0,
    ...followed("rolodex"),
  });
}

/** Within reach whole, once the user asks for all `count` of it. */
export function useWithinReach(count: number, asked: boolean) {
  const sources = useSources();
  return useQuery({
    queryKey: [...PEOPLE_KEY, "reach", count],
    queryFn: async () => (await sources.rolodexPages({ reach: count, limit: 1 })).within_reach,
    enabled: asked,
  });
}

/** One page whole; null when no page is at the path or holds the handle. */
export function useRolodexPage(ref: PageRef | null) {
  return useQuery(rolodexPageQuery(useSources(), ref));
}

export function rolodexPageQuery(sources: Pick<AtlasSources, "rolodexPage">, ref: PageRef | null) {
  return queryOptions<RolodexPage | null>({
    queryKey: [...PEOPLE_KEY, "page", ref],
    queryFn: () => (ref ? sources.rolodexPage(ref) : Promise.resolve(null)),
    enabled: ref !== null,
    ...kept,
  });
}

/** A source note's markdown; null when there is none at the path. */
export function useSourceNote(path: string | null) {
  const sources = useSources();
  return useQuery<string | null>({
    queryKey: [...PEOPLE_KEY, "source", path],
    queryFn: () => sources.rolodexSource(path ?? ""),
    enabled: path !== null,
  });
}

/** How many changes History reads at a time: the newest, then each Show older changes. */
export const HISTORY_PAGE = 50;

/** A page's changes, newest first, read `HISTORY_PAGE` at a time. */
export function useRolodexHistory(path: string | null) {
  const sources = useSources();
  return useInfiniteQuery({
    queryKey: [...PEOPLE_KEY, "history", path],
    queryFn: ({ pageParam }) => sources.rolodexHistory(path ?? "", pageParam),
    initialPageParam: 0,
    getNextPageParam: (last: RolodexChange[], read: RolodexChange[][]) =>
      last.length < HISTORY_PAGE ? undefined : read.flat().length,
    enabled: path !== null,
  });
}

/** Undoes one change; rejects with the engine's words when a later change touched its files. */
export function useUndoChange() {
  const sources = useSources();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (change: string) => sources.rolodexUndo(change),
    onSuccess: () => readPeopleAgain(queries),
  });
}
