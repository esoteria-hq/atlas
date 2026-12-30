// Each page's first reads, asked before the user opens the page so it draws at once.
import {
  type FetchInfiniteQueryOptions,
  type FetchQueryOptions,
  type QueryClient,
  type QueryKey,
  useQueryClient,
} from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";
import { autoReviewQuery } from "../api/auto-review";
import { backsApi } from "../api/backs";
import { connectorsQuery, waysInQuery } from "../api/connectors";
import { customMcpQuery, mcpCatalogQuery } from "../api/custom-mcp";
import { publicFeedsQuery, publicSourcesQuery } from "../api/local-connectors";
import { documentsQuery } from "../api/documents";
import { chatPageQuery } from "../api/chat-pages";
import { accountApi } from "../api/engine-account";
import { connectorsApi } from "../api/engine-connectors";
import { useEngine } from "../api/engine-context";
import { documentsApi } from "../api/engine-documents";
import { memoryApi } from "../api/engine-memory";
import { routinesApi } from "../api/engine-routines";
import { startsApi } from "../api/engine-starts";
import { trailApi } from "../api/engine-trail";
import { vaultApi } from "../api/engine-vault";
import { worthApi } from "../api/engine-worth";
import { executionCardsQuery } from "../api/executions";
import { campaignsQuery } from "../api/campaigns";
import { allPublishedQuery } from "../api/published-files";
import { skillsQuery } from "../api/skills";
import { teammateTemplatesQuery } from "../api/teammates";
import { areaFinancialQuery, financialQuery, type WorkArea } from "../api/financial";
import { firstDiscoveryQuery } from "../api/first-discovery";
import { homeResultsQuery } from "../api/home-results";
import { meetingsApi } from "../api/live-meetings";
import { mailAccountQuery } from "../api/mail";
import { openItemsQuery } from "../api/open-items";
import { prospectListsQuery } from "../api/prospect-lists";
import { meetingsQuery } from "../api/meetings";
import { peopleQuery } from "../api/people";
import { memoryFilesQuery, memoryOverviewQuery } from "../api/memory";
import { repQuery } from "../api/rep";
import { rolodexApi, rolodexListQuery } from "../api/rolodex-pages";
import { routineSuggestionsQuery, routineTemplatesQuery, routinesQuery } from "../api/routines";
import { devicesQuery, settingsQuery, timeZoneQuery } from "../api/settings";
import { trailQuery } from "../api/trail";
import { secretsQuery, vaultQuery } from "../api/vault-reads";
import { tallyQuery } from "../api/worth";
import { dayOf, type Zone } from "../lib/day-clock";
import { dayWindow, monthWindow, namedIn } from "./calendar/calendar-words";
import type { SessionList } from "../store/sessions";
import { loadPageAhead, oneAtATimeWhenIdle } from "./lazy-page";
import { pageView } from "./window-pages";
import type { Section } from "./shell/nav";
import { BUSINESS, startsQuery } from "./work";

type Ahead = (queries: QueryClient) => Promise<void>;

/** Every page's first reads, so a new page can't be missed: one with none says why beside its
 * []. */
export type PageReads = Record<Section, Ahead[]>;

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

/** The user's zone, by whose clock the pages ask for a day or a month: read before either is. */
async function zoneFirst(engine: EngineClient, queries: QueryClient): Promise<Zone> {
  const zone = timeZoneQuery(accountApi.of(engine));
  await ahead(zone)(queries);
  return queries.getQueryData(zone.queryKey)?.name;
}

function dayAhead(engine: EngineClient, today: Date): Ahead {
  return async (queries) => {
    const zone = await zoneFirst(engine, queries);
    const day = dayWindow(dayOf(today.getTime(), zone), zone);
    await ahead(meetingsQuery(meetingsApi.of(engine), ...day))(queries);
  };
}

function monthAhead(engine: EngineClient, today: Date): Ahead {
  const rolodex = rolodexApi.of(engine);
  return async (queries) => {
    const zone = await zoneFirst(engine, queries);
    const day = dayOf(today.getTime(), zone);
    const window = monthWindow(day.getFullYear(), day.getMonth(), zone);
    const meetings = meetingsQuery(meetingsApi.of(engine), ...window);
    await ahead(meetings)(queries);
    const read = queries.getQueryData(meetings.queryKey);
    if (read) await ahead(peopleQuery(rolodex, namedIn(read.meetings)))(queries);
  };
}

export function pageReads(engine: EngineClient, today = new Date()): PageReads {
  const account = accountApi.of(engine);
  const connectorsSource = connectorsApi.of(engine);
  const documentsSource = documentsApi.of(engine);
  const backs = backsApi.of(engine);
  const trailSource = trailApi.of(engine);
  const worth = worthApi.of(engine);
  const routines = routinesApi.of(engine);
  const starts = startsApi.of(engine);
  const rolodex = rolodexApi.of(engine);
  const vault = vaultApi.of(engine);
  const memory = memoryApi.of(engine);

  const userRep = ahead(repQuery(account));
  const cards = ahead(executionCardsQuery(engine));
  const connectors = ahead(connectorsQuery(connectorsSource));
  const documents = ahead(documentsQuery(documentsSource, backs));
  const trail = pagesAhead(trailQuery(trailSource));
  const money = [ahead(financialQuery(worth)), ahead(tallyQuery(worth))];
  // The Work page reads what needs the user, the Trail, the suggestions, the skills and every
  // area's starts; an area page the money too, and its own money. Finance's money picture is never
  // read ahead: the money apps are read only as Finance opens
  // (docs/adr/2026-11-18-the-round-never-reads-money-apps.md).
  const work = [
    cards,
    connectors,
    trail,
    ahead(routineSuggestionsQuery(routines)),
    ahead(skillsQuery(engine)),
    ...BUSINESS.map((one) => ahead(startsQuery(starts, one.id))),
  ];
  const area = (id: WorkArea) => [...work, ...money, ahead(areaFinancialQuery(worth, id))];
  return {
    make: [ahead(allPublishedQuery(engine))],
    library: [ahead(allPublishedQuery(engine)), documents],
    // Sales its campaigns and the lists Atlas fills, Operations Atlas's open items.
    sales: [...area("sales"), ahead(campaignsQuery(engine)), ahead(prospectListsQuery(engine))],
    marketing: [...area("marketing"), documents],
    finance: area("finance"),
    operations: [...area("operations"), ahead(openItemsQuery(engine))],
    // Everyone's first rows; the people the Calendar names come with its meetings.
    rolodex: [pagesAhead(rolodexListQuery(rolodex, "all"))],
    calendar: [monthAhead(engine, today)],
    approvals: [cards],
    routines: [
      ahead(routinesQuery(routines)),
      ahead(routineSuggestionsQuery(routines)),
      ahead(routineTemplatesQuery(routines)),
      ahead(settingsQuery(account)),
      ahead(timeZoneQuery(account)),
      connectors,
    ],
    plugins: [
      ahead(teammateTemplatesQuery(engine)),
      ahead(skillsQuery(engine)),
      connectors,
      ahead(waysInQuery(connectorsSource)),
      ahead(customMcpQuery(engine)),
      ahead(mcpCatalogQuery(engine)),
      ahead(publicSourcesQuery(engine)),
      ahead(publicFeedsQuery(engine)),
    ],
    connectors: [
      connectors,
      ahead(waysInQuery(connectorsSource)),
      ahead(customMcpQuery(engine)),
      ahead(mcpCatalogQuery(engine)),
      ahead(publicSourcesQuery(engine)),
      ahead(publicFeedsQuery(engine)),
    ],
    settings: [
      userRep,
      ahead(settingsQuery(account)),
      ahead(devicesQuery(account)),
      ahead(timeZoneQuery(account)),
      ahead(autoReviewQuery(engine)),
      ahead(mailAccountQuery(connectorsSource)),
      ahead(vaultQuery(vault)),
      ahead(secretsQuery(engine)),
    ],
    documents: [documents],
    trail: [trail, ...money],
    memory: [ahead(memoryOverviewQuery(memory)), ahead(memoryFilesQuery(memory))],
    home: [
      userRep,
      cards,
      ahead(homeResultsQuery(engine)),
      ahead(firstDiscoveryQuery(engine)),
      dayAhead(engine, today),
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

const CHATS_AHEAD = 10;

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

export function useReadPageAhead(): (section: Section) => void {
  const engine = useEngine();
  const queries = useQueryClient();
  return (section) => {
    void loadPageAhead(pageView(section));
    if (engine.state !== "open") return;
    for (const read of pageReads(engine)[section]) void read(queries);
  };
}
