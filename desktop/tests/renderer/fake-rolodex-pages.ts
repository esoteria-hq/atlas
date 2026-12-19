// The Rolodex's pages behind the fake engine, answering as the engine does
// (atlas/api/rolodex_pages.py).
import {
  RPC_ERROR_CODES,
  type ListTab,
  type PageOwed,
  type RolodexChange,
  type RolodexFirstFill,
  type RolodexPage,
  type RolodexPageEntry,
  type RolodexPagesParams,
  type RolodexPagesResult,
  type RolodexTab,
  type ReachEntry,
  type Relationship,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";
import { invalid } from "./fake-rolodex";

type Method =
  | "rolodex.pages"
  | "rolodex.page"
  | "rolodex.source"
  | "rolodex.history"
  | "rolodex.undo"
  | "rolodex.create"
  | "rolodex.merge";

/** Someone as a test seeds them: what their page's entry and top block hold. */
export interface PersonSeed {
  name: string | null;
  email: string;
  /** Their other addresses. */
  also: string[];
  title: string | null;
  company: string | null;
  relationship: Relationship | null;
  colleague: boolean;
  pitch: boolean;
  left_out: boolean;
  labels: string[];
  tab: RolodexTab | null;
  /** Unix seconds. */
  last_touch_at: number | null;
  /** What one of them owes the other next. */
  next_step: PageOwed | null;
}

const KIND_OF_FOLDER: Partial<Record<string, RolodexPageEntry["kind"]>> = {
  companies: "company",
  deals: "deal",
  topics: "topic",
};

/** A page's entry as the engine lists it, with what a test gives over plain defaults. */
export function entryOf(fields: Partial<RolodexPageEntry> & { path: string; name: string }) {
  return {
    kind: KIND_OF_FOLDER[fields.path.split("/")[0] ?? ""] ?? "person",
    title: null,
    company: null,
    company_name: null,
    relationship: null,
    colleague: false,
    pitch: false,
    left_out: null,
    last_touch: null,
    waiting_on_user: false,
    user_owes: 0,
    labels: [],
    updated: "2026-10-23",
    tab: null,
    emails: [],
    open_deal: null,
    deal: null,
    people: [],
    shown_on: [],
    ...fields,
  } satisfies RolodexPageEntry;
}

/** A page whole around its entry, with what a test gives over an empty one; shown as written
 * unless the test says how the engine shows it. */
export function pageOf(entry: RolodexPageEntry, fields: Partial<RolodexPage> = {}): RolodexPage {
  return {
    entry,
    version: "v1",
    handles: [],
    website: null,
    domains: [],
    people: [],
    companies: [],
    owes: [],
    deals: [],
    body: "",
    shown_body: fields.body ?? "",
    links_to: [],
    linked_from: [],
    connections: [],
    overview: null,
    sections: [],
    ...fields,
  };
}

const FIRST_HEADING: Record<RolodexPageEntry["kind"], string> = {
  person: "About them",
  company: "About the company",
  deal: "About the deal",
  topic: "About the topic",
};

/** A page's sections as the engine folds them (atlas/store/rolodex_sections.py): one per `## `
 * heading, the words before any "About them"; the page's own when a test gives them. */
export function sectionsOf(page: RolodexPage): RolodexPage["sections"] {
  if (page.sections.length > 0) return page.sections;
  const found: RolodexPage["sections"] = [];
  let heading = FIRST_HEADING[page.entry.kind];
  let lines: string[] = [];
  const close = () => {
    const markdown = lines.join("\n").trim();
    if (markdown) found.push({ heading, preview: null, markdown });
  };
  for (const line of page.shown_body.split("\n")) {
    const match = /^## +(.+?)\s*$/.exec(line);
    if (match?.[1]) {
      close();
      heading = match[1];
      lines = [];
    } else if (!/^# /.test(line)) lines.push(line);
  }
  close();
  return found;
}

/** Someone a test seeds (rolodex-week.ts's rows) as their page: their addresses its handles and
 * emails, their tab, labels and last touch its top block's, and what they owe its owes. */
export function pageFromRow(row: PersonSeed, fields: Partial<RolodexPage> = {}): RolodexPage {
  const name = row.name ?? row.email;
  const slug = name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
  const step = row.next_step;
  return pageOf(
    entryOf({
      path: `people/${slug}.md`,
      name,
      title: row.title,
      company_name: row.company,
      relationship: row.relationship,
      colleague: row.colleague,
      pitch: row.pitch,
      left_out: row.left_out ? "user" : null,
      last_touch: row.last_touch_at
        ? new Date(row.last_touch_at * 1000).toISOString().slice(0, 10)
        : null,
      user_owes: step?.who === "user" ? 1 : 0,
      labels: row.labels,
      tab: row.tab,
      emails: [row.email, ...row.also],
    }),
    {
      handles: [row.email, ...row.also],
      owes: step ? [{ ...step }] : [],
      ...fields,
    },
  );
}

const LISTS: readonly ListTab[] = [
  "all",
  "owed",
  "clients",
  "prospects",
  "partners",
  "investors",
  "advisors",
  "vendors",
  "colleagues",
  "cold",
  "not_sure_yet",
  "no_reply_yet",
  "pitches",
  "personal",
  "companies",
  "deals",
  "topics",
  "pipeline",
  "waiting",
];
const WORK_TABS: Partial<Record<string, ListTab>> = {
  client: "clients",
  prospect: "prospects",
  partner: "partners",
  investor: "investors",
  advisor: "advisors",
  vendor: "vendors",
  personal: "personal",
};
const GOES_COLD = new Set<string>(["clients", "prospects", "partners", "investors", "advisors"]);
const DAY_MS = 86_400_000;

/** The lists an entry shows on today, as the engine works them out (`_shown_on`). */
export function shownOn(entry: RolodexPageEntry, now = Date.now()): ListTab[] {
  if (entry.kind === "company") return ["companies"];
  if (entry.kind === "deal") return ["deals"];
  if (entry.kind === "topic") return ["topics"];
  const on = new Set<ListTab>(entry.tab ? [entry.tab] : []);
  const theirs = WORK_TABS[entry.relationship ?? ""];
  if (entry.colleague && theirs) on.add(theirs);
  if (!entry.pitch) on.add("all");
  if (entry.user_owes > 0) on.add("owed");
  const today = new Date(now).toISOString().slice(0, 10);
  const quiet = entry.last_touch
    ? Math.floor((Date.parse(today) - Date.parse(entry.last_touch)) / DAY_MS)
    : null;
  if (GOES_COLD.has(entry.tab ?? "") && !entry.left_out && quiet !== null && quiet >= 12)
    on.add("cold");
  const owedOrWaits = entry.user_owes > 0 || entry.waiting_on_user;
  if ((entry.tab === "clients" || entry.tab === "prospects") && (owedOrWaits || entry.open_deal))
    on.add("pipeline");
  if (entry.waiting_on_user) on.add("waiting");
  return LISTS.filter((list) => on.has(list));
}

function inOrder(list: ListTab, entries: RolodexPageEntry[]): RolodexPageEntry[] {
  const by = (...keys: ((e: RolodexPageEntry) => number | string)[]) =>
    entries.sort((a, b) => {
      for (const key of keys) {
        const [x, y] = [key(a), key(b)];
        if (x !== y) return x < y ? 1 : -1;
      }
      return a.name.localeCompare(b.name);
    });
  const owedOrWaits = (e: RolodexPageEntry) => Number(e.user_owes > 0 || e.waiting_on_user);
  if (list === "waiting") return by((e) => e.updated);
  if (list === "pipeline")
    return by(
      owedOrWaits,
      (e) => e.open_deal?.amount ?? 0,
      (e) => e.updated,
    );
  return by(
    (e) => Number(e.user_owes > 0),
    (e) => Number(e.waiting_on_user),
    (e) => Number(e.shown_on.includes("cold")),
    (e) => e.last_touch ?? "",
  );
}

const addressName = (address: string) =>
  (address.split("@")[0] ?? "")
    .split(/[._-]+/)
    .filter(Boolean)
    .map((w) => (w[0] ?? "").toUpperCase() + w.slice(1))
    .join(" ");

const wordsOf = (text: string) =>
  text
    .toLowerCase()
    .split(/[^\p{L}\p{N}]+/u)
    .filter(Boolean);

const UNREADABLE = {
  code: RPC_ERROR_CODES.INTERNAL_ERROR,
  message: "Atlas couldn't read the Rolodex.",
};

export class FakeRolodexPages {
  /** Every page whole, by path. */
  readonly pages = new Map<string, RolodexPage>();
  /** Source notes' markdown, by path. */
  readonly sources = new Map<string, string>();
  /** Every change, newest first. */
  changes: RolodexChange[] = [];
  /** The ids of changes a later change touched: undoing them is refused. */
  readonly touchedSince = new Set<string>();
  firstFill: RolodexFirstFill = {
    begun: true,
    done: true,
    going_on: false,
    reached_back_to: null,
    people_left: null,
    stopped_by: null,
  };
  withinReach: ReachEntry[] = [];
  /** Every rolodex.pages read's params, in order. */
  readonly asked: RolodexPagesParams[] = [];
  /** Every change undone, by id, in order. */
  readonly undone: string[] = [];
  /** Every page asked for, by path or handle, in order. */
  readonly opened: string[] = [];
  /** True refuses every read of the list and of a page, as an engine that can't read the folder. */
  failing = false;
  private held: (() => void)[] | null = null;

  /** Holds rolodex.pages answers back; the returned call sends them, in order. */
  holdAnswers(): () => void {
    this.held = [];
    return () => {
      const held = this.held ?? [];
      this.held = null;
      for (const send of held) send();
    };
  }

  add(page: RolodexPage): RolodexPage {
    this.pages.set(page.entry.path, page);
    return page;
  }

  /** Puts everyone a test seeds in as their page. */
  fromRows(rows: readonly PersonSeed[]): void {
    for (const row of rows) this.add(pageFromRow(row));
  }

  private listed(asked: RolodexPagesParams): RolodexPagesResult {
    const every = [...this.pages.values()].map((page) => ({
      ...page.entry,
      shown_on: shownOn(page.entry),
    }));
    const limit = Math.max(1, Math.min(asked.limit ?? 50, 200));
    const skip = asked.skip ?? 0;
    const wanted = new Set((asked.named ?? []).map((guest) => guest.trim().toLowerCase()));
    const base = asked.named
      ? every.filter(
          (entry) =>
            entry.kind === "person" &&
            [entry.name, ...entry.emails, ...entry.emails.map(addressName)].some((said) =>
              wanted.has(said.toLowerCase()),
            ),
        )
      : asked.words?.trim()
        ? this.entries(asked.words, every).slice(0, limit)
        : every;
    const tab = asked.tab ?? "all";
    const ordered =
      asked.named || asked.words?.trim()
        ? base
        : inOrder(
            tab,
            base.filter((entry) => entry.shown_on.includes(tab)),
          );
    const rows = asked.named || asked.words?.trim() ? ordered : ordered.slice(skip, skip + limit);
    const reach = base === every ? this.withinReach : [];
    return {
      pages: rows,
      more: !asked.named && !asked.words?.trim() && ordered.length > skip + limit,
      counts: LISTS.map((list) => ({
        tab: list,
        count: base.filter((entry) => entry.shown_on.includes(list)).length,
      })),
      first_fill: { ...this.firstFill },
      within_reach: structuredClone(reach.slice(0, asked.reach ?? 0)),
      within_reach_count: reach.length,
    };
  }

  private entries(
    words: string | null | undefined,
    every: RolodexPageEntry[] = [...this.pages.values()].map((page) => page.entry),
  ): RolodexPageEntry[] {
    const asked = wordsOf(words ?? "");
    const shown = asked.length
      ? every.filter((entry) => {
          const theirs = wordsOf(
            [entry.name, entry.title, entry.company_name, ...entry.labels].join(" "),
          );
          return asked.every((word) => theirs.some((w) => w.startsWith(word)));
        })
      : every;
    return shown.sort((a, b) => a.name.localeCompare(b.name));
  }

  readonly handlers: Pick<FakeEngine["handlers"], Method> = {
    "rolodex.pages": (asked, { answer, refuse }) => {
      if (this.failing) return refuse(UNREADABLE);
      this.asked.push(asked);
      const send = () => answer(this.listed(asked));
      if (this.held) this.held.push(send);
      else send();
    },
    "rolodex.page": ({ path, handle }, { answer, refuse }) => {
      if (this.failing) return refuse(UNREADABLE);
      if (!path && !handle) return refuse(invalid("a page's path or a handle is required"));
      this.opened.push(path ?? handle ?? "");
      const page = path
        ? this.pages.get(path)
        : [...this.pages.values()].find((one) =>
            one.handles.some((held) => held.toLowerCase() === handle?.toLowerCase()),
          );
      answer({
        page: page
          ? {
              ...structuredClone(page),
              entry: { ...structuredClone(page.entry), shown_on: shownOn(page.entry) },
              sections: sectionsOf(page),
            }
          : null,
      });
    },
    "rolodex.source": ({ path }, { answer, refuse }) => {
      if (!path.startsWith("raw/")) return refuse(invalid(`'${path}' is no source note's path`));
      answer({ text: this.sources.get(path) ?? null });
    },
    "rolodex.history": ({ path, limit = 50, skip = 0 }, { answer }) =>
      answer({
        changes: this.changes
          .filter((change) => !path || change.paths.includes(path))
          .slice(skip, skip + limit),
      }),
    "rolodex.undo": ({ change }, { answer, refuse }) => {
      const undone = this.changes.find((one) => one.id === change);
      if (!undone) return refuse(invalid(`no change ${change}`));
      if (this.touchedSince.has(change)) {
        return refuse(invalid("A later change touched the same page; undo that one first."));
      }
      this.undone.push(change);
      const undo: RolodexChange = {
        id: `undo-${change}`,
        at: "2026-10-23T12:00:00+00:00",
        by: "user",
        why: "Undo, from History",
        paths: undone.paths,
      };
      this.changes = [undo, ...this.changes];
      answer({ change: undo });
    },
    "rolodex.create": (params, { answer, refuse }) => {
      const name = params.name.trim();
      if (!name) return refuse(invalid("Name is required."));
      const slug =
        name
          .toLowerCase()
          .replace(/[^a-z0-9]+/g, "-")
          .replace(/^-|-$/g, "") || "entry";
      const folder = params.kind === "person" ? "people" : "companies";
      const path = `${folder}/${slug}.md`;
      const handles = params.handles ?? [];
      const domains = params.domains ?? [];
      const page: RolodexPage = {
        entry: {
          path,
          kind: params.kind,
          name,
          title: params.title ?? null,
          company: params.company ?? null,
          company_name: params.company ?? null,
          relationship: params.relationship ?? null,
          colleague: false,
          pitch: false,
          left_out: null,
          last_touch: null,
          waiting_on_user: false,
          user_owes: 0,
          labels: [],
          updated: "2026-10-23",
          tab: params.kind === "person" ? "not_sure_yet" : null,
          emails: handles.filter((h) => h.includes("@")),
          open_deal: null,
          deal: null,
          people: [],
          shown_on: params.kind === "company" ? ["companies"] : ["all", "not_sure_yet"],
        },
        version: "v1",
        handles,
        website: params.website ?? null,
        domains,
        people: [],
        companies: [],
        owes: [],
        deals: [],
        body: params.notes ? `# ${name}\n\n${params.notes}` : `# ${name}`,
        shown_body: params.notes ? `# ${name}\n\n${params.notes}` : `# ${name}`,
        links_to: [],
        linked_from: [],
        connections: [],
        overview: null,
        sections: [],
      };
      this.pages.set(path, page);
      const change: RolodexChange = {
        id: `create-${this.changes.length + 1}`,
        at: "2026-10-23T12:00:00+00:00",
        by: "user",
        why: `Added ${name}`,
        paths: [path],
      };
      this.changes = [change, ...this.changes];
      answer({ path, change });
    },
    "rolodex.merge": ({ keep_path, merge_path }, { answer, refuse }) => {
      const keep = this.pages.get(keep_path);
      const src = this.pages.get(merge_path);
      if (!keep || !src) return refuse(invalid("Page not found."));
      if (keep_path === merge_path) return refuse(invalid("Choose two different pages."));
      if (keep.entry.kind !== src.entry.kind)
        return refuse(invalid("Pages must be the same kind."));
      const mergedHandles = [...new Set([...keep.handles, ...src.handles])];
      this.pages.set(keep_path, {
        ...keep,
        handles: mergedHandles,
        entry: {
          ...keep.entry,
          emails: mergedHandles.filter((h) => h.includes("@")),
        },
      });
      this.pages.delete(merge_path);
      const change: RolodexChange = {
        id: `merge-${this.changes.length + 1}`,
        at: "2026-10-23T12:00:00+00:00",
        by: "user",
        why: `Merged ${src.entry.name} into ${keep.entry.name}`,
        paths: [keep_path, merge_path],
      };
      this.changes = [change, ...this.changes];
      answer({ path: keep_path, merged: merge_path, rewritten: [], change });
    },
  };
}
