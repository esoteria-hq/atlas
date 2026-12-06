// Each page's first reads, asked before the user opens the page so it draws at once: every page's
// once Atlas answers after launch, one at a time while the window is idle, and a page's as the
// pointer comes over its way in; and the newest chats' newest pages. A Rolodex page is never read
// ahead: reading it has Atlas write its overview (PageRow). A read the
// window already holds, from this session or the page copy, isn't asked again here; the page
// reads it again itself as it opens.
import {
  type FetchInfiniteQueryOptions,
  type FetchQueryOptions,
  type QueryClient,
  type QueryKey,
  useQueryClient,
} from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";
import { atlasBalanceQuery } from "../api/atlas-balance";
import { autoReviewQuery } from "../api/auto-review";
import { connectorsQuery, waysInQuery } from "../api/connectors";
import { customMcpQuery, mcpCatalogQuery } from "../api/custom-mcp";
import { publicFeedsQuery, publicSourcesQuery } from "../api/local-connectors";
import { documentsQuery } from "../api/documents";
import { chatPageQuery } from "../api/chat-pages";
import { useEngine } from "../api/engine-context";
import { executionCardsQuery } from "../api/executions";
import { campaignsQuery } from "../api/campaigns";
import { allPublishedQuery } from "../api/published-files";
import { skillsQuery } from "../api/skills";
import { areaFinancialQuery, financialQuery, type WorkArea } from "../api/financial";
import { firstDiscoveryQuery } from "../api/first-discovery";
import { homeResultsQuery } from "../api/home-results";
import { mailAccountQuery } from "../api/mail";
import { openItemsQuery } from "../api/open-items";
import { prospectListsQuery } from "../api/prospect-lists";
import { meetingsQuery } from "../api/meetings";
import { peopleQuery } from "../api/people";
import { memoryFilesQuery, memoryOverviewQuery } from "../api/memory";
import { repQuery } from "../api/rep";
import { rolodexListQuery } from "../api/rolodex-pages";
import {
  routineSuggestionsQuery,
  routineTemplatesQuery,
  routinesQuery,
  upcomingQuery,
} from "../api/routines";
import { devicesQuery, settingsQuery, timeZoneQuery } from "../api/settings";
import { type AtlasSources, useSources } from "../api/sources";
import { trailQuery } from "../api/trail";
import { secretsQuery, vaultQuery } from "../api/vault-reads";
import { tallyQuery } from "../api/worth";
import { dayWindow, monthWindow, namedIn } from "./calendar/calendar-words";
import type { SessionList } from "../store/sessions";
import { loadPageAhead, oneAtATimeWhenIdle } from "./lazy-page";
import { pageView } from "./window-pages";
import type { Section } from "./shell/nav";
import { AREAS, startsQuery } from "./work";

/** One read asked ahead; settles once it is answered, refused, or already held. */
type Ahead = (queries: QueryClient) => Promise<void>;

/** Every page's first reads, so a new page can't be missed: one with none says why beside its
 * []. */
export type PageReads = Record<Section, Ahead[]>;

/** A read asked ahead that fails is let go, so its page asks as if it never was, drawing its
 * loading state rather than its failure while it does. */
const letFailureGo = (queries: QueryClient, queryKey: QueryKey) =>
  queries.removeQueries({
    queryKey,
    exact: true,
    predicate: (query) => query.state.status === "error" && query.getObserversCount() === 0,
  });

function ahead<T, E, D, K extends QueryKey>(options: FetchQueryOptions<T, E, D, K>): Ahead {
  return async (queries) => {
    if (queries.getQueryData(options.queryKey) !== undefined) return;
    await queries.prefetchQuery(options);
    letFailureGo(queries, options.queryKey);
  };
}

function pagesAhead<T, E, D, K extends QueryKey, P>(
  options: FetchInfiniteQueryOptions<T, E, D, K, P>,
): Ahead {
  return async (queries) => {
    if (queries.getQueryData(options.queryKey) !== undefined) return;
    await queries.prefetchInfiniteQuery(options);
    letFailureGo(queries, options.queryKey);
  };
}

/** The month's meetings, then the people they name, as the Calendar reads them (one people read
 * for the month, `namedIn`), so its faces show at once. */
function monthAhead(sources: AtlasSources, today: Date): Ahead {
  const meetings = meetingsQuery(sources, ...monthWindow(today.getFullYear(), today.getMonth()));
  return async (queries) => {
    await ahead(meetings)(queries);
    const read = queries.getQueryData(meetings.queryKey);
    if (read) await ahead(peopleQuery(sources, namedIn(read.meetings)))(queries);
  };
}

/** What each page draws first, as its own hooks read it, in the order the window reads them
 * ahead. Approvals' cards come with the window (store/approvals.ts). */
export function pageReads(
  sources: AtlasSources,
  engine: EngineClient,
  today = new Date(),
): PageReads {
  const rep = ahead(repQuery(sources));
  const cards = ahead(executionCardsQuery(engine));
  const connectors = ahead(connectorsQuery(sources));
  const documents = ahead(documentsQuery(sources));
  const trail = pagesAhead(trailQuery(sources));
  const money = [ahead(financialQuery(sources)), ahead(tallyQuery(sources))];
  // The Work page reads what needs the user, the Trail, the suggestions, the skills and every
  // area's starts (FIX-SPEC-R6 S5, S6); an area page the money too, and its own money. Finance's
  // money picture is never read ahead: the money apps are read only as Finance opens
  // (docs/adr/2026-11-18-the-round-never-reads-money-apps.md).
  const work = [
    cards,
    connectors,
    trail,
    ahead(routineSuggestionsQuery(sources)),
    ahead(skillsQuery(engine)),
    ...AREAS.map((one) => ahead(startsQuery(sources, one.id))),
  ];
  const area = (id: WorkArea) => [...work, ...money, ahead(areaFinancialQuery(sources, id))];
  return {
    // Make's gallery, read ahead so ⌘K's Made group has pieces before Make is opened (S18).
    make: [ahead(allPublishedQuery(engine))],
    // Sales its campaigns and the lists Atlas fills, Operations Atlas's open items.
    sales: [...area("sales"), ahead(campaignsQuery(engine)), ahead(prospectListsQuery(engine))],
    marketing: [...area("marketing"), documents],
    finance: area("finance"),
    operations: [...area("operations"), ahead(openItemsQuery(engine))],
    // Everyone's first rows; the people the Calendar names come with its meetings.
    rolodex: [pagesAhead(rolodexListQuery(sources, "all"))],
    calendar: [monthAhead(sources, today)],
    approvals: [cards],
    // The morning brief's switch and time stand on its row (routines/MorningBrief.tsx); the say
    // box, its chips and Ideas are the templates; Coming up reads the calendar through the
    // engine's listing, reused for five minutes.
    routines: [
      ahead(routinesQuery(sources)),
      ahead(routineSuggestionsQuery(sources)),
      ahead(routineTemplatesQuery(sources)),
      ahead(upcomingQuery(sources)),
      ahead(settingsQuery(sources)),
      connectors,
    ],
    connectors: [
      connectors,
      ahead(waysInQuery(sources)),
      ahead(customMcpQuery(engine)),
      ahead(mcpCatalogQuery(engine)),
      ahead(publicSourcesQuery(engine)),
      ahead(publicFeedsQuery(engine)),
    ],
    settings: [
      rep,
      ahead(settingsQuery(sources)),
      ahead(devicesQuery(sources)),
      ahead(timeZoneQuery(sources)),
      ahead(atlasBalanceQuery(sources)),
      ahead(autoReviewQuery(engine)),
      ahead(mailAccountQuery(sources)),
      // Read ahead into the window, never kept on disk (api/vault-reads.ts).
      ahead(vaultQuery(sources)),
      ahead(secretsQuery(engine)),
    ],
    documents: [documents],
    trail: [trail, ...money],
    memory: [ahead(memoryOverviewQuery(sources)), ahead(memoryFilesQuery(sources))],
    home: [
      rep,
      cards,
      ahead(homeResultsQuery(engine)),
      ahead(firstDiscoveryQuery(engine)),
      ahead(meetingsQuery(sources, ...dayWindow(today))),
      documents,
      trail,
      ...money,
    ],
    // Never read ahead: reading one has Atlas write its overview (PageRow).
    person: [],
    company: [],
    deal: [],
    topic: [],
    // One of many, opened by its id; the newest chats' pages come with readChatsAhead.
    meeting: [],
    session: [],
    work,
    // Shown before or in place of the window's pages, each reading as it opens.
    onboarding: [],
    grants: [],
    plan: [],
    signedOut: [],
    settingUpHere: [],
    connectElsewhere: [],
  };
}

/** Reads every page's first reads once, one at a time while the window is idle, from when Atlas
 * first answers. Returns the stop. */
export function readPagesAhead(
  engine: EngineClient,
  queries: QueryClient,
  reads: PageReads,
): () => void {
  let stop: (() => void) | null = null;
  const begin = () => {
    stop ??= oneAtATimeWhenIdle(
      Object.values(reads)
        .flat()
        .map((read) => () => read(queries)),
    );
  };
  if (engine.state === "open") begin();
  const off = engine.onState((state) => {
    if (state === "open") begin();
  });
  return () => {
    off();
    stop?.();
  };
}

/** How many of the newest chats the window reads ahead. */
const CHATS_AHEAD = 10;

/** Reads the newest chats' newest pages once, one at a time while the window is idle, from when the
 * chat list first answers, so they open at once (api/chat-pages.ts). Returns the stop. */
export function readChatsAhead(
  engine: EngineClient,
  queries: QueryClient,
  { $sessions }: SessionList,
): () => void {
  let stop: (() => void) | null = null;
  const off = $sessions.subscribe(({ sessions }) => {
    if (stop || !sessions.length) return;
    stop = oneAtATimeWhenIdle(
      sessions.slice(0, CHATS_AHEAD).map(
        ({ id }) =>
          () =>
            ahead(chatPageQuery(engine, id))(queries),
      ),
    );
  });
  return () => {
    off();
    stop?.();
  };
}

/** Loads a page's code and reads its first reads now, as the pointer comes over its way in; no
 * reads while Atlas isn't answering, when the page will say so itself. */
export function useReadPageAhead(): (section: Section) => void {
  const sources = useSources();
  const engine = useEngine();
  const queries = useQueryClient();
  return (section) => {
    void loadPageAhead(pageView(section));
    if (engine.state !== "open") return;
    for (const read of pageReads(sources, engine)[section]) void read(queries);
  };
}
