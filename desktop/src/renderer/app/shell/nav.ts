// Where the main window can go (old Atlas apps/desktop/src/renderer/lib/atlas-nav.ts): the rail's
// pages in order, the Work page and the work areas under its row, the pages its account menu
// lists, the screens reached from other pages, and the takeovers. What draws each place is its
// folder's `page.ts` (`app/window-pages.ts`).
import { type GoItem, isGoPage } from "../../../preload/bridge";
import type { IconName } from "../../components/icon";
import { type Places, type Section, TAKEOVERS } from "../../lib/nav-places";
import { AREAS, type Area, BUSINESS, DRAWN } from "../work/areas";

export { type Places, type Section, TAKEOVERS };

export interface Destination {
  section: Section;
  label: string;
  icon: IconName;
}

export const DAY: readonly Destination[] = [
  { section: "home", label: "Home", icon: "home" },
  { section: "approvals", label: "Needs you", icon: "yes" },
  { section: "calendar", label: "Calendar", icon: "cal" },
];

/** The Work page: every business area on one page, opened by the rail's Work row. */
export const WORK_PAGE: Destination = { section: "work", label: "Work", icon: "work" };

const areaPlace = (area: Area): Destination => ({
  section: area.id,
  label: area.label,
  icon: area.icon,
});

/** Atlas's work by area (`app/work/areas.ts`, `DRAWN`): the rows under the Work row, which its
 * chevron shows or hides; the business areas in the table's order, then Make. */
export const WORK: readonly Destination[] = [
  ...BUSINESS,
  ...DRAWN.filter((area) => !BUSINESS.includes(area)),
].map(areaPlace);

export const RECORDS: readonly Destination[] = [
  { section: "rolodex", label: "People", icon: "people" },
  { section: "library", label: "Library", icon: "layers" },
];

/** What Atlas does on its own, and what it can do. */
export const ATLAS: readonly Destination[] = [
  { section: "routines", label: "Routines", icon: "repeat" },
  { section: "plugins", label: "Plugins", icon: "puzzle" },
];

const GO_RECORDS: readonly Destination[] = [
  { section: "calendar", label: "Calendar", icon: "cal" },
  { section: "rolodex", label: "People", icon: "people" },
  { section: "routines", label: "Routines", icon: "repeat" },
];

/** The rail's pages, in three groups: the user's day, their business (the Work page, its areas and
 * the records), and Atlas itself. What Atlas knows opens when asked, by voice, ⌘K or the account
 * menu, not from the rail. */
export const PAGES: readonly Destination[] = [...DAY, WORK_PAGE, ...WORK, ...RECORDS, ...ATLAS];

/**
 * The Go keys, fixed over every area, drawn or not, so a key never moves: index 0 to 9 is ⌘1 to ⌘9,
 * then ⌘0.
 */
export const GO_KEYS: readonly { section: Section; key: string; drawn: boolean }[] = [
  { section: "home" as const, drawn: true },
  { section: "approvals" as const, drawn: true },
  ...AREAS.map((area) => ({ section: area.id, drawn: area.rail })),
  ...GO_RECORDS.map((page) => ({ section: page.section, drawn: true })),
]
  .slice(0, 10)
  .map((place, i) => ({ ...place, key: String((i + 1) % 10) }));

export const GO_MENU: readonly GoItem[] = GO_KEYS.flatMap((place) => {
  const page = PAGES.find((each) => each.section === place.section);
  const { section } = place;
  return place.drawn && page && isGoPage(section)
    ? [{ page: section, label: page.label, key: place.key }]
    : [];
});

export const ACCOUNT_MENU: readonly Destination[] = [
  { section: "trail", label: "Activity", icon: "clock" },
  { section: "connectors", label: "Connectors", icon: "plug" },
  { section: "settings", label: "Settings", icon: "gear" },
];

export const ELSEWHERE: readonly Destination[] = [
  { section: "documents", label: "Documents", icon: "doc" },
  { section: "memory", label: "What Atlas knows", icon: "book" },
];

/** Every page ⌘K can go to, rail or not. It holds no area whose `rail` is false. */
export const EVERY_PAGE: readonly Destination[] = [...PAGES, ...ACCOUNT_MENU, ...ELSEWHERE];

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
  settingUpHere: "Setting up",
  connectElsewhere: "Connect",
};

/** Pages that keep their place while the user opens and closes something inside them. */
export const KEEPS_ITS_PLACE: readonly Section[] = [
  "trail",
  "plugins",
  "library",
  "settings",
  "make",
];

export const RAIL_PARENT: Partial<Record<Section, Section>> = {
  documents: "library",
  connectors: "plugins",
  memory: "settings",
  meeting: "calendar",
  person: "rolodex",
  company: "rolodex",
  deal: "rolodex",
  topic: "rolodex",
};

export function sectionLabel(section: Section): string {
  const page = EVERY_PAGE.find((d) => d.section === section);
  return page?.label ?? OFF_RAIL[section] ?? section;
}
