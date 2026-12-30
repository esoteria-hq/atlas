// Fixtures for the area board's tests: the reads a board is drawn from, and one way to draw it.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { atom } from "nanostores";
import { type Reach, ReachContext, type ReachStore } from "../../src/renderer/store/reach";
import { ChatContext, type ChatStores } from "../../src/renderer/app/session/chat-context";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import type {
  ArtifactView,
  CampaignView,
  OpenDeal,
  OpenItemView,
  ProspectListView,
  ProspectRowView,
  RolodexPageEntry,
} from "../../src/contract/generated";
import type { DocSummary } from "../../src/renderer/api/documents";
import { EngineContext } from "../../src/renderer/api/engine-context";
import type { CalendarMeeting } from "../../src/renderer/api/meetings";
import type { EngineClient } from "../../src/shared/engine-client";
import {
  applyTestSources,
  installNullSources,
  type TestSourcePatch,
  type TestSources,
} from "./test-sources";
import { type Area, type AreaId, areaById } from "../../src/renderer/app/work/areas";
import type { BoardReads } from "../../src/renderer/app/work/board";
import type { AreaChat } from "../../src/renderer/app/work/board/board-data";
import { ApprovalsContext, createApprovals } from "../../src/renderer/store/approvals";
import { createJoined, JoinedContext } from "../../src/renderer/store/joined";
import { createNavigator, type Navigator, NavigatorContext } from "../../src/renderer/store/nav";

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

export type DocOverrides = Partial<DocSummary> & {
  from?: string;
  taskId?: string;
  routine?: { id: string; name: string };
  skillId?: string;
  area?: NonNullable<NonNullable<DocSummary["origin"]>["area"]>;
  file?: string;
  session?: string;
  page?: boolean;
  meetingId?: string | null;
  startsAt?: string;
  notAMeeting?: boolean;
};

export function doc(id: string, extra: DocOverrides = {}): DocSummary {
  const {
    from,
    taskId,
    routine,
    skillId,
    area,
    file,
    session,
    page,
    meetingId,
    startsAt,
    notAMeeting,
    meeting,
    origin,
    attachment,
    ...rest
  } = extra;
  const mergedMeeting = {
    ...(meetingId !== undefined ? { id: meetingId } : {}),
    ...(startsAt !== undefined ? { startsAt } : {}),
    ...(notAMeeting !== undefined ? { notAMeeting } : {}),
    ...meeting,
  };
  const mergedOrigin = {
    ...(from !== undefined ? { from } : {}),
    ...(taskId !== undefined ? { taskId } : {}),
    ...(routine !== undefined ? { routine } : {}),
    ...(skillId !== undefined ? { skillId } : {}),
    ...(area !== undefined ? { area } : {}),
    ...origin,
  };
  const mergedAttachment = {
    ...(file !== undefined ? { file } : {}),
    ...(session !== undefined ? { session } : {}),
    ...(page !== undefined ? { page } : {}),
    ...attachment,
  };
  return {
    id,
    kind: "document",
    title: `Read ${id}`,
    line: `What read ${id} says first.`,
    at: new Date(NOW - 3_600_000).toISOString(),
    forDate: "2026-11-13",
    readAt: null,
    ...rest,
    ...(Object.keys(mergedMeeting).length ? { meeting: mergedMeeting } : {}),
    ...(Object.keys(mergedOrigin).length ? { origin: mergedOrigin } : {}),
    ...(Object.keys(mergedAttachment).length ? { attachment: mergedAttachment } : {}),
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
    people: [],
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

export function meeting(
  id: string,
  startHour: number,
  extra: Partial<CalendarMeeting> = {},
): CalendarMeeting {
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
  } as CalendarMeeting;
}

/** A chat the engine lists in an area, unnamed: its first message is `Words of <id>`. */
export function chat(id: string, extra: Partial<AreaChat> = {}): AreaChat {
  return { id, title: "", preview: `Words of ${id}`, ...extra };
}

/** "RevOps heads": three kept rows, Atlas getting their work emails now (two in), one row's
 * signal found an hour ago, and a research of it waiting on the user's yes. */
export const REVOPS: ProspectListView = {
  id: "pl_revops",
  name: "RevOps heads",
  created_at: SECONDS - 86_400,
  rows: 3,
  columns: [
    { id: "name", kind: "given", filled: 3, total: 3, filling: false },
    { id: "company", kind: "given", filled: 3, total: 3, filling: false },
    { id: "email", kind: "filled", filled: 2, total: 3, filling: true },
    { id: "signal", kind: "signal", filled: 1, total: 3, filling: false },
  ],
  waiting_card_ids: ["card-research"],
};

const person = (row: number, name: string, company: string, email = ""): ProspectRowView => ({
  row,
  name,
  title: "",
  company,
  place: "",
  email,
  phone: "",
  signal: null,
});

/** REVOPS's kept rows: its third row was dropped, so the last is the fourth. */
export const REVOPS_ROWS: ProspectRowView[] = [
  {
    ...person(1, "Sarah Chen", "Wingtip", "sarah@wingtip.example"),
    signal: {
      question: "Is the company hiring for sales?",
      answer: "Yes, two SDR roles",
      why: "Its careers page lists them",
      at: SECONDS - 3_600,
    },
  },
  person(2, "Tom Okafor", "Globex", "tom@globex.example"),
  person(4, "Priya Shah", "Fabrikam"),
];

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
    prospectLists: null,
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
  const sources: TestSourcePatch = {
    fileSheets: async (id) => {
      asked.push(`fileSheets:${id}`);
      return { sheets: [{ name: "Sheet 1", rows: sheets[id] ?? [], truncated }] };
    },
    fileText: async (id) => {
      asked.push(`fileText:${id}`);
      return { text: texts[id] ?? "", truncated: false };
    },
    fileBytes: async (id) => {
      asked.push(`fileBytes:${id}`);
      throw new Error("no bytes in the tests");
    },
    people: async () => {
      asked.push("people:undefined");
      return { people: [], reading: null };
    },
    /* allow-word: rep */ rep: async () => {
      asked.push("rep:undefined"); // allow-word: rep
      return { name: "Jordan Avery", addresses: ["jordan@acme.example"] };
    },
  };
  return { sources, asked };
}

/** An engine that answers each method `answers` names with what its function gives (a throw is
 * a refusal), and counts each request. */
export function fakeEngineReads(answers: Record<string, (params: unknown) => unknown>) {
  const asked: string[] = [];
  const engine = {
    request: async (method: string, params: unknown) => {
      asked.push(method);
      const answer = answers[method];
      if (!answer) throw new Error(`no answer for ${method}`);
      return answer(params);
    },
  };
  return { engine, asked };
}

/** The chats a tile asks Atlas in, with none in them. */
const CHATS = { sessions: { refresh: async () => undefined } } as unknown as ChatStores;

/** An engine with nothing waiting on the user, for the needs a person's card reads. */
const QUIET = {
  state: "closed",
  request: () => new Promise(() => undefined),
  command: () => new Promise(() => undefined),
  on: () => () => undefined,
  onEvent: () => () => undefined,
  onState: () => () => undefined,
  onProfileEvent: () => () => undefined,
} as unknown as EngineClient;

const IN_REACH: ReachStore = {
  $reach: atom<Reach>("open"),
  $pressHeld: atom(false),
  checkNow: async () => "signed-in",
};

/** Draws `node` over a query client, the given sources, a navigator and an engine. */
export function draw(
  node: ReactNode,
  {
    sources = fakeSources().sources,
    navigator = createNavigator(),
    engine: given = fakeEngineReads({}).engine,
  }: {
    sources?: TestSourcePatch;
    navigator?: Navigator;
    engine?: ReturnType<typeof fakeEngineReads>["engine"];
  } = {},
) {
  const engine = { ...QUIET, ...given };
  installNullSources(engine as unknown as EngineClient);
  applyTestSources(engine as unknown as EngineClient, sources);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const joined = createJoined();
  const approvals = createApprovals(QUIET);
  const wrapped = (inner: ReactNode) => (
    <QueryClientProvider client={client}>
      <EngineContext value={engine as never}>
        <NavigatorContext value={navigator}>
          <ReachContext value={IN_REACH}>
            <ChatContext value={CHATS}>
              <ApprovalsContext value={approvals}>
                <JoinedContext value={joined}>{inner}</JoinedContext>
              </ApprovalsContext>
            </ChatContext>
          </ReachContext>
        </NavigatorContext>
      </EngineContext>
    </QueryClientProvider>
  );
  const drawn = render(wrapped(node));
  const redraw = (next: ReactNode) => drawn.rerender(wrapped(next));
  return { ...drawn, redraw, client, navigator };
}

/** The shelves drawn, by their keys, in order. */
export const shelvesDrawn = (container: HTMLElement) =>
  [...container.querySelectorAll("[data-shelf]")].map((shelf) => shelf.getAttribute("data-shelf"));

export function must<T>(value: T | null | undefined): T {
  if (value === null || value === undefined) throw new Error("expected a value");
  return value;
}

/** Sources whose `name` read is held until the test releases or refuses it; every other read
 * as `base` answers it. */
export function holding<K extends keyof TestSources>(name: K, base = fakeSources()) {
  let release: (value: unknown) => void = () => undefined;
  let refuse: (error: Error) => void = () => undefined;
  const answer = new Promise((done, fail) => {
    release = done;
    refuse = fail;
  });
  const sources: TestSourcePatch = {
    ...base.sources,
    [name]: (id: string) => {
      base.asked.push(`${String(name)}:${id}`);
      return answer;
    },
  };
  return { sources, asked: base.asked, release, refuse };
}

/**
 * Whether anything matching `selector` was ever in `container` from now on, even if taken out
 * again.
 */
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
