// Fixtures for the area board's tests (FIX-SPEC-AREAS 10, Builder B): the reads a board is drawn
// from, each as small as the rules read, and one way to draw a board or a tile over them. Demo
// data only (Jordan Avery's world: Acme, Contoso, Globex, Fabrikam, Wingtip).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import type {
  ArtifactView,
  CampaignView,
  OpenDeal,
  OpenItemView,
  RolodexPageEntry,
} from "../../src/contract/generated";
import type { DocSummary } from "../../src/renderer/api/documents";
import type { Meeting } from "../../src/renderer/api/meetings";
import { type AtlasSources, SourcesContext } from "../../src/renderer/api/sources";
import { type Area, type AreaId, areaById } from "../../src/renderer/app/work/areas";
import type { BoardReads } from "../../src/renderer/app/work/board";
import type { AreaChat } from "../../src/renderer/app/work/board/board-data";
import { createJoined, JoinedContext } from "../../src/renderer/store/joined";
import { createNavigator, type Navigator, NavigatorContext } from "../../src/renderer/store/nav";

/** 2026-11-13 15:00 UTC, in ms. */
export const NOW = Date.UTC(2026, 10, 13, 15, 0);
const SECONDS = NOW / 1000;

export function area(id: AreaId): Area {
  const found = areaById(id);
  if (!found) throw new Error(`no area ${id}`);
  return found;
}

export function campaign(id: string, extra: Partial<CampaignView> = {}): CampaignView {
  return {
    id,
    revision: 1,
    status: "running",
    origin_task_id: `task-${id}`,
    session_id: `chat-${id}`,
    plan: { name: `Campaign ${id}` } as CampaignView["plan"],
    skill_versions: {},
    progress: { people: 200, sent: 120, replied: 14 },
    blockers: [],
    created_at: SECONDS - 86_400 * 3,
    updated_at: SECONDS - 86_400 * 2,
    ...extra,
  };
}

export function file(
  id: string,
  name: string,
  session: string,
  extra: Partial<ArtifactView> = {},
): ArtifactView {
  const office = /\.(xlsx|csv|pptx)$/i.test(name);
  return {
    id,
    task_id: `task-${id}`,
    session_id: session,
    reply_id: null,
    name,
    kind: office ? "office" : name.endsWith(".png") ? "image" : "doc",
    media_type: "application/octet-stream",
    size: 1000,
    digest: `d-${id}`,
    created_at: SECONDS - 3_600,
    ...extra,
  } as ArtifactView;
}

export function doc(id: string, extra: Partial<DocSummary> = {}): DocSummary {
  return {
    id,
    kind: "document",
    title: `Read ${id}`,
    line: `What read ${id} says first.`,
    at: new Date(NOW - 3_600_000).toISOString(),
    forDate: "2026-11-13",
    readAt: null,
    ...extra,
  };
}

export function page(path: string, extra: Partial<RolodexPageEntry> = {}): RolodexPageEntry {
  const name = path
    .replace(/^.*\//, "")
    .replace(/\.md$/, "")
    .split("-")
    .map((w) => w[0]?.toUpperCase() + w.slice(1))
    .join(" ");
  return {
    path,
    kind: path.startsWith("companies/") ? "company" : "person",
    name,
    title: "VP Sales",
    company: null,
    company_name: "Acme",
    relationship: null,
    colleague: false,
    pitch: false,
    left_out: null,
    last_touch: "2026-11-10",
    waiting_on_user: false,
    user_owes: 0,
    labels: [],
    updated: "2026-11-12",
    tab: "prospects",
    emails: [],
    open_deal: null,
    ...extra,
  } as RolodexPageEntry;
}

/** An open deal as `rolodex.pages` sends it, in USD, with no close date and no one in touch. */
export function openDeal(amount: number, extra: Partial<OpenDeal> = {}): OpenDeal {
  return {
    name: "Pilot",
    amount,
    currency: "USD",
    stage: "meeting",
    close: null,
    last_touch: null,
    ...extra,
  };
}

/** An open item as `open_item.list` sends it: Operations', someone else's move, opened two days
 * ago, due on no day, looked at again tomorrow, started in the chat `chat-<id>`. */
export function openItem(id: string, heading: string, extra: Partial<OpenItemView> = {}) {
  const item: OpenItemView = {
    id,
    heading,
    whose_move: "them",
    people: [],
    since: SECONDS - 2 * 86_400,
    deadline: null,
    next_check: SECONDS + 86_400,
    area: "operations",
    session_id: `chat-${id}`,
    ...extra,
  };
  return item;
}

export function meeting(id: string, startHour: number, extra: Partial<Meeting> = {}): Meeting {
  const start = new Date(NOW);
  start.setHours(startHour, 0, 0, 0);
  return {
    id,
    title: `Meeting ${id}`,
    start: start.toISOString(),
    end: new Date(start.getTime() + 30 * 60_000).toISOString(),
    attendees: ["Dana Ortiz", "Sam Lee"],
    brief: { state: "none" },
    ...extra,
  } as Meeting;
}

/** A chat the engine lists in an area, unnamed: its first message is `Words of <id>`. */
export function chat(id: string, extra: Partial<AreaChat> = {}): AreaChat {
  return { id, title: "", preview: `Words of ${id}`, ...extra };
}

/** A board's reads with nothing in them, for `areaId`. */
export function emptyReads(areaId: AreaId, extra: Partial<BoardReads> = {}): BoardReads {
  return {
    area: area(areaId),
    now: NOW,
    chats: [],
    working: new Set(),
    campaigns: [],
    files: [],
    documents: [],
    today: "2026-11-13",
    pages: [],
    connected: [],
    notConnected: [],
    money: null,
    meetings: null,
    going: [],
    open: null,
    picture: null,
    ...extra,
  };
}

/** Sources that answer every read with nothing, `fileSheets` with `sheets`, and count each read. */
export function fakeSources(
  sheets: Record<string, string[][]> = {},
  truncated = false,
  texts: Record<string, string> = {},
) {
  const asked: string[] = [];
  const sources = new Proxy(
    {},
    {
      get: (_, name: string) => async (id: string) => {
        asked.push(`${name}:${id}`);
        if (name === "fileSheets")
          return { sheets: [{ name: "Sheet 1", rows: sheets[id] ?? [], truncated }] };
        if (name === "fileText") return { text: texts[id] ?? "", truncated: false };
        if (name === "fileBytes") throw new Error("no bytes in the tests");
        if (name === "people") return { people: [] };
        if (name === "rep") return { name: "Jordan Avery", addresses: ["jordan@acme.example"] };
        return null;
      },
    },
  ) as AtlasSources;
  return { sources, asked };
}

/** Draws `node` over a query client, the given sources and a navigator. */
export function draw(
  node: ReactNode,
  {
    sources = fakeSources().sources,
    navigator = createNavigator(),
  }: { sources?: AtlasSources; navigator?: Navigator } = {},
) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const joined = createJoined();
  const wrapped = (inner: ReactNode) => (
    <QueryClientProvider client={client}>
      <SourcesContext value={sources}>
        <NavigatorContext value={navigator}>
          <JoinedContext value={joined}>{inner}</JoinedContext>
        </NavigatorContext>
      </SourcesContext>
    </QueryClientProvider>
  );
  const drawn = render(wrapped(node));
  /** Draws `next` in its place, over the same client, sources and navigator. */
  const redraw = (next: ReactNode) => drawn.rerender(wrapped(next));
  return { ...drawn, redraw, client, navigator };
}

/** The shelves drawn, by their keys, in order. */
export const shelvesDrawn = (container: HTMLElement) =>
  [...container.querySelectorAll("[data-shelf]")].map((shelf) => shelf.getAttribute("data-shelf"));

/** `value`, failing the test where it is missing. */
export function must<T>(value: T | null | undefined): T {
  if (value === null || value === undefined) throw new Error("expected a value");
  return value;
}

/** Sources whose `name` read is held until the test releases or refuses it (M-21); every other read
 * as `base` answers it. */
export function holding(name: string, base = fakeSources()) {
  let release: (value: unknown) => void = () => undefined;
  let refuse: (error: Error) => void = () => undefined;
  const answer = new Promise((done, fail) => {
    release = done;
    refuse = fail;
  });
  const sources = new Proxy(base.sources, {
    get: (target, asked, receiver): unknown =>
      asked === name
        ? (id: string) => {
            base.asked.push(`${name}:${id}`);
            return answer;
          }
        : Reflect.get(target, asked, receiver),
  });
  return { sources, asked: base.asked, release, refuse };
}

/** Whether anything matching `selector` was ever in `container`, from now on: what is there now,
 * and every node added after, kept even if it was taken out again (M-21's "never in the DOM"). */
export function everDrawn(container: Element, selector: string) {
  let seen = container.querySelector(selector) !== null;
  const look = (records: MutationRecord[]) => {
    for (const record of records)
      for (const node of record.addedNodes)
        if (node instanceof Element && (node.matches(selector) || node.querySelector(selector)))
          seen = true;
    if (container.querySelector(selector)) seen = true;
  };
  const watch = new MutationObserver(look);
  watch.observe(container, { subtree: true, childList: true, attributes: true });
  return () => {
    look(watch.takeRecords());
    return seen;
  };
}
