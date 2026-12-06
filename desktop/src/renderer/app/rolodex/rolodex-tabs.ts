// The Rolodex's tabs and finding over its pages (old Atlas apps/desktop/src/renderer/views/atlas/
// RolodexModel.ts; .scratch/rolodex-wiki/spec.md, The app): each tab as the engine's list it
// shows (the engine says who each holds, in what order, and how many: rolodex.pages), the tabs
// worth showing with their counts, and a find on screen that matches a name, a company or a label
// however it is accented while the engine's own answer comes.
import type {
  ListTab,
  RolodexPageEntry,
  RolodexTab as EngineTab,
  TabCount,
} from "../../../contract/generated";
import { daysSince, QUIET_DAYS } from "./people-words";

export type RolodexTab =
  | "owed"
  | "clients"
  | "prospects"
  | "partners"
  | "investors"
  | "advisors"
  | "vendors"
  | "colleagues"
  | "cold"
  | "met"
  | "oneway"
  | "pitches"
  | "setaside"
  | "companies"
  | "deals"
  | "topics"
  | "all";

export const TABS: readonly { key: RolodexTab; label: string }[] = [
  { key: "owed", label: "You owe" },
  { key: "clients", label: "Clients" },
  { key: "prospects", label: "Prospects" },
  { key: "partners", label: "Partners" },
  { key: "investors", label: "Investors" },
  { key: "advisors", label: "Advisors" },
  { key: "vendors", label: "Vendors" },
  { key: "colleagues", label: "Colleagues" },
  { key: "cold", label: "Going cold" },
  { key: "met", label: "Not sure yet" },
  { key: "oneway", label: "No reply yet" },
  { key: "pitches", label: "Pitches" },
  { key: "setaside", label: "Personal and not tracked" },
  { key: "companies", label: "Companies" },
  { key: "deals", label: "Deals" },
  { key: "topics", label: "Topics" },
  { key: "all", label: "Everyone" },
];

/** The tabs of pages that aren't people, which sit apart from the people's (RolodexPage's
 * `WhoToShow`): none is anyone's relationship. */
export const PAGE_TABS: readonly RolodexTab[] = ["companies", "deals", "topics"];

export const isRolodexTab = (key: string | null | undefined): key is RolodexTab =>
  TABS.some((tab) => tab.key === key);

/** The engine's tab in the Rolodex's own names. */
const OWN: Record<EngineTab, RolodexTab> = {
  clients: "clients",
  prospects: "prospects",
  partners: "partners",
  investors: "investors",
  advisors: "advisors",
  vendors: "vendors",
  not_sure_yet: "met",
  no_reply_yet: "oneway",
  pitches: "pitches",
  colleagues: "colleagues",
  personal: "setaside",
};

/** Each tab as the engine names its list. */
export const LIST_OF: Record<RolodexTab, ListTab> = {
  owed: "owed",
  clients: "clients",
  prospects: "prospects",
  partners: "partners",
  investors: "investors",
  advisors: "advisors",
  vendors: "vendors",
  colleagues: "colleagues",
  cold: "cold",
  met: "not_sure_yet",
  oneway: "no_reply_yet",
  pitches: "pitches",
  setaside: "personal",
  companies: "companies",
  deals: "deals",
  topics: "topics",
  all: "all",
};

/** The relationships that go cold when quiet: everyone else is quiet by nature. */
const GOES_COLD = new Set<RolodexTab>([
  "clients",
  "prospects",
  "partners",
  "investors",
  "advisors",
]);

/** The tab a person's page puts them on, in the Rolodex's names; null for a company or someone on
 * no tab. */
export const tabOf = (entry: RolodexPageEntry): RolodexTab | null =>
  entry.tab ? OWN[entry.tab] : null;

/** A day from a top block (YYYY-MM-DD), read at its noon so no time zone moves it a day. */
export const noonOf = (day: string | null | undefined) => (day ? `${day}T12:00:00` : null);

/** How many days quiet since `lastTouch` (YYYY-MM-DD), on the calendar of `zone`, when that is
 * twelve or more; null while not quiet, and for no touch. */
export function daysGoneQuiet(
  lastTouch: string | null | undefined,
  now: number,
  zone: string | null | undefined,
): number | null {
  const days = daysSince(lastTouch, now, zone);
  return days !== null && days >= QUIET_DAYS ? days : null;
}

/** Quiet twelve days or more with someone whose relationship goes cold, and not left out. */
export function isCold(
  entry: RolodexPageEntry,
  now: number,
  zone: string | null | undefined,
): boolean {
  const tab = tabOf(entry);
  if (entry.kind !== "person" || entry.left_out || !tab || !GOES_COLD.has(tab)) return false;
  return daysGoneQuiet(entry.last_touch, now, zone) !== null;
}

/** Whether a page the engine answered shows on a tab. */
export const inTab = (entry: RolodexPageEntry, tab: RolodexTab): boolean =>
  entry.shown_on.includes(LIST_OF[tab]);

/** The tab the page opens on (brand v5): Everyone, with who needs the user first. */
export const OPENING_TAB: RolodexTab = "all";

/** How many a tab holds, as the engine counted it. */
export const countOf = (counts: readonly TabCount[], tab: RolodexTab): number =>
  counts.find((each) => each.tab === LIST_OF[tab])?.count ?? 0;

/** The tabs worth showing, each with how many it holds; an empty one hides unless it is Everyone
 * or the one lit. */
export function tabsFor(counts: readonly TabCount[], lit: RolodexTab) {
  return TABS.map((tab) => ({ ...tab, count: countOf(counts, tab.key) })).filter(
    (tab) => tab.count > 0 || tab.key === "all" || tab.key === lit,
  );
}

/** Text folded for finding: no accents, lower case, single spaces. */
export const fold = (text: string) =>
  text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/\s+/g, " ").trim();

/** Whether a page fits what was typed, on screen, before the engine answers. */
export function findHit(entry: RolodexPageEntry, find: string): boolean {
  const words = fold(find);
  if (!words) return true;
  const hay = [entry.name, entry.title, entry.company_name, ...entry.labels]
    .filter(Boolean)
    .join(" ");
  return fold(hay).includes(words);
}

/** The tab to keep lit while finding: this one when it has hits, else Everyone when it has any,
 * else Companies, Deals or Topics, else Pitches (the hits Everyone leaves out), else Everyone. */
export function tabForFind(counts: readonly TabCount[], lit: RolodexTab): RolodexTab {
  const holding: readonly RolodexTab[] = [lit, "all", ...PAGE_TABS, "pitches"];
  return holding.find((tab) => countOf(counts, tab) > 0) ?? "all";
}
