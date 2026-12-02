// Where the main window can go (old Atlas apps/desktop/src/renderer/lib/atlas-nav.ts): the rail's
// pages in order, the work areas its Work menu lists, the pages its account menu lists, the screens
// reached from other pages, and the takeovers. What draws each place is its folder's `page.ts`
// (`app/window-pages.ts`).
import { type GoItem, isGoPage } from "../../../preload/bridge";
import type { IconName } from "../../components/icon";
import type { PageView } from "../window-pages";
import { AREAS, type Area, DRAWN, MORE_ROW } from "../work/areas";

/** Every place the window can go, each added by the `page.ts` that draws it, so a new page edits
 * no list here (`app/window-pages.ts`):
 * `declare module "../shell/nav" { interface Places { calendar: typeof pages.calendar } }`.
 * The index holds every place to a page, so tsc fails one added as anything else in its file. */
export interface Places {
  [id: string]: PageView;
}

/** The ids the files add, without the index. */
export type Section = keyof {
  [K in keyof Places as string extends K ? never : number extends K ? never : K]: Places[K];
};

export interface Destination {
  section: Section;
  label: string;
  icon: IconName;
}

/** The rail's first group, the day: Home and Needs you. */
export const DAY: readonly Destination[] = [
  { section: "home", label: "Home", icon: "home" },
  { section: "approvals", label: "Needs you", icon: "yes" },
];

/** The rail's most work rows, ever (REDESIGN-R6 2.1). A sixth drawn area lands on the More page. */
export const MOST_WORK_ROWS = 5;

const areaPlace = (area: Area): Destination => ({
  section: area.id,
  label: area.label,
  icon: area.icon,
});

/** The rail's work group from the drawn areas (S2, R158), in the table's order: five at most,
 * then a `More` row to the page of every area once a sixth is drawn. Today: Make, Sales, Finance. */
export function workRows(drawn: readonly Area[]): Destination[] {
  const rows = drawn.slice(0, MOST_WORK_ROWS).map(areaPlace);
  if (drawn.length > MOST_WORK_ROWS) rows.push({ section: "work", ...MORE_ROW });
  return rows;
}

/** Atlas's work by area (`app/work/areas.ts`, `DRAWN`): the menu the rail's one Work row opens
 * beside it, so the areas take one row of the chats' room. */
export const WORK: readonly Destination[] = workRows(DRAWN);

/** The rail's records, under the Work row: the user's own. */
export const RECORDS: readonly Destination[] = [
  { section: "calendar", label: "Calendar", icon: "cal" },
  { section: "rolodex", label: "Rolodex", icon: "people" },
  { section: "routines", label: "Routines", icon: "repeat" },
];

/** The rail's pages, in order: the day, the work, the records (R156); the work's through its Work
 * menu. What Atlas knows is on by default and opens when asked, by voice, ⌘K or Settings, not
 * from the rail. */
export const PAGES: readonly Destination[] = [...DAY, ...WORK, ...RECORDS];

/** The Go keys (S3, R158): fixed by the table's order over every area, drawn or not, so a key
 * never moves when an area is drawn. Index 0 to 9 is ⌘1 to ⌘9, then ⌘0. An area that is not
 * drawn keeps its key and has no item: its key does nothing. */
export const GO_KEYS: readonly { section: Section; key: string; drawn: boolean }[] = [
  ...DAY.map((page) => ({ section: page.section, drawn: true })),
  ...AREAS.map((area) => ({ section: area.id, drawn: area.rail })),
  ...RECORDS.map((page) => ({ section: page.section, drawn: true })),
]
  .slice(0, 10)
  .map((place, i) => ({ ...place, key: String((i + 1) % 10) }));

/** The View menu's Go items (S3): each drawn page with its rail word and its fixed key. */
export const GO_MENU: readonly GoItem[] = GO_KEYS.flatMap((place) => {
  const page = PAGES.find((each) => each.section === place.section);
  const { section } = place;
  return place.drawn && page && isGoPage(section)
    ? [{ page: section, label: page.label, key: place.key }]
    : [];
});

/** The account row's menu, under the account line: What Atlas did, Connectors and Settings, the
 * pages the user opens less often than the rail's, kept off its rows so the chats have its room. */
export const ACCOUNT_MENU: readonly Destination[] = [
  { section: "trail", label: "What Atlas did", icon: "layers" },
  { section: "connectors", label: "Connectors", icon: "plug" },
  { section: "settings", label: "Settings", icon: "gear" },
];

/** Pages not in the rail that ⌘K goes to. */
export const ELSEWHERE: readonly Destination[] = [
  { section: "documents", label: "Documents", icon: "doc" },
  { section: "memory", label: "What Atlas knows", icon: "book" },
];

/** Every page ⌘K can go to, rail or not. It holds no area whose `rail` is false (R158), and not
 * the More page until it is a rail row. */
export const EVERY_PAGE: readonly Destination[] = [...PAGES, ...ACCOUNT_MENU, ...ELSEWHERE];

/** Screens not in the rail, by the word their crumbs use. */
const OFF_RAIL: Partial<Record<Section, string>> = {
  approvals: "Needs you",
  session: "Session",
  meeting: "Meeting",
  person: "Person",
  company: "Company",
  deal: "Deal",
  topic: "Topic",
  onboarding: "Welcome",
  grants: "Permissions",
  signedOut: "Signed out",
  plan: "Your plan",
  whereAtlasWorks: "Where Atlas works",
  settingUpHere: "Setting up",
};

/** Takeovers (GLOSSARY.md): no rail, no bar, no swipe or Escape-back, and never a place Back
 * returns to. */
export const TAKEOVERS: readonly Section[] = [
  "onboarding",
  "grants",
  "signedOut",
  "plan",
  "whereAtlasWorks",
  "settingUpHere",
];

/** Pages that keep their place (the tab, what was typed in Find, focus) while the user opens and
 * closes something inside them; every other page starts afresh on each visit. */
export const KEEPS_ITS_PLACE: readonly Section[] = ["trail", "settings", "make"];

/** A screen reached from a rail page lights that page in the rail. */
export const RAIL_PARENT: Partial<Record<Section, Section>> = {
  documents: "home",
  memory: "settings",
  meeting: "calendar",
  person: "rolodex",
  company: "rolodex",
  deal: "rolodex",
  topic: "rolodex",
};

/** The product's word for a screen, as crumbs say it. */
export function sectionLabel(section: Section): string {
  const page = EVERY_PAGE.find((d) => d.section === section);
  return page?.label ?? OFF_RAIL[section] ?? section;
}
