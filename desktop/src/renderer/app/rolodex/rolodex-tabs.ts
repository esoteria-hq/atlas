// The Rolodex's tabs, and finding over its pages on screen while the engine's own answer comes.
import type {
  ListTab,
  RolodexPageEntry,
  RolodexPagesResult,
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
  { key: "setaside", label: "Personal" },
  { key: "companies", label: "Companies" },
  { key: "deals", label: "Deals" },
  { key: "topics", label: "Topics" },
  { key: "all", label: "Everyone" },
];

export const PAGE_TABS: readonly RolodexTab[] = ["companies", "deals", "topics"];

export const isRolodexTab = (key: string | null | undefined): key is RolodexTab =>
  TABS.some((tab) => tab.key === key);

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

const GOES_COLD = new Set<RolodexTab>([
  "clients",
  "prospects",
  "partners",
  "investors",
  "advisors",
]);

export const tabOf = (entry: RolodexPageEntry): RolodexTab | null =>
  entry.tab ? OWN[entry.tab] : null;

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

export const inTab = (entry: RolodexPageEntry, tab: RolodexTab): boolean =>
  entry.shown_on.includes(LIST_OF[tab]);

export const OPENING_TAB: RolodexTab = "all";

export const countOf = (counts: readonly TabCount[], tab: RolodexTab): number =>
  counts.find((each) => each.tab === LIST_OF[tab])?.count ?? 0;

export function tabsFor(counts: readonly TabCount[], lit: RolodexTab) {
  return TABS.map((tab) => ({ ...tab, count: countOf(counts, tab.key) })).filter(
    (tab) => tab.count > 0 || tab.key === "all" || tab.key === lit,
  );
}

export const fold = (text: string) =>
  text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/\s+/g, " ").trim();

export function findHit(entry: RolodexPageEntry, find: string): boolean {
  const words = fold(find);
  if (!words) return true;
  const hay = [entry.name, entry.title, entry.company_name, ...entry.labels]
    .filter(Boolean)
    .join(" ");
  return fold(hay).includes(words);
}

export function tabForFind({
  found,
  browse,
  words,
}: {
  found: RolodexPagesResult;
  browse: RolodexTab;
  words: string;
}): RolodexTab {
  const holding: readonly RolodexTab[] = [browse, "all", ...PAGE_TABS, "pitches"];
  if (found.find_complete === true) {
    const name = fold(words);
    const [first, second] = found.pages.filter((page) => fold(page.name) === name);
    if (first && !second) {
      const tab = holding.find((key) => inTab(first, key));
      if (tab) return tab;
    }
  }
  return holding.find((tab) => countOf(found.counts, tab) > 0) ?? "all";
}
